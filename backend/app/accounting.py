"""Double-entry accounting engine: validation, workflow, audit trail, reversal, period lock, closing."""
import hashlib
import json
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import event, func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import get_history

from .models import (Account, AuditLog, CostCenter, JournalEntry, JournalLine, Period, Sequence,
                     PL_TYPES)

D = Decimal
ZERO = D("0.00")
# Approval matrix: manual entry total up to X can be approved by role; above needs Finance Manager.
APPROVAL_MATRIX = [
    (D("50000"), ["CHIEF_ACCOUNTANT", "FINANCE_MANAGER"]),
    (D("10000000000"), ["FINANCE_MANAGER"]),
]


class AccountingError(Exception):
    pass


def q2(x) -> Decimal:
    return D(str(x)).quantize(D("0.01"))


# ---------------------------------------------------------------------------------------------
# Immutability guard: posted entries and their lines cannot be modified or deleted silently
# ---------------------------------------------------------------------------------------------
@event.listens_for(Session, "before_flush")
def _guard_posted(session, flush_context, instances):
    for obj in list(session.deleted):
        if isinstance(obj, JournalLine) and obj.entry is not None and obj.entry.status == "POSTED":
            raise AccountingError("Posted journal lines cannot be deleted; use a reversal entry.")
        if isinstance(obj, JournalEntry) and obj.status == "POSTED":
            raise AccountingError("Posted journal entries cannot be deleted; use a reversal entry.")
    for obj in list(session.dirty):
        if isinstance(obj, JournalLine):
            entry_status = _db_status(session, obj.entry_id)
            if entry_status == "POSTED" and session.is_modified(obj, include_collections=False):
                raise AccountingError("Posted journal lines cannot be modified; use a reversal or adjustment.")
        elif isinstance(obj, JournalEntry):
            hist_status = get_history(obj, "status")
            old = hist_status.deleted[0] if hist_status.deleted else obj.status
            if old == "POSTED":
                changed = [a.key for a in obj.__mapper__.column_attrs
                           if get_history(obj, a.key).has_changes()]
                allowed = {"reversed_by_id", "reversal_of_id"}
                if set(changed) - allowed:
                    raise AccountingError("Posted journal entries are immutable (attempted change: %s)."
                                          % ",".join(sorted(set(changed) - allowed)))


def _db_status(session, entry_id):
    row = session.connection().execute(
        select(JournalEntry.status).where(JournalEntry.id == entry_id)).first()
    return row[0] if row else None


# ---------------------------------------------------------------------------------------------
# Audit log with hash chain
# ---------------------------------------------------------------------------------------------
def audit(session: Session, username: str, action: str, entity: str, entity_id, detail=None):
    session.flush()  # autoflush is off: make pending audit rows visible before chaining
    last = session.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(1)).scalars().first()
    prev = last.hash if last else "GENESIS"
    ts = datetime.utcnow()
    detail_s = json.dumps(detail, default=str, ensure_ascii=False) if detail is not None else ""
    payload = f"{prev}|{ts.isoformat()}|{username}|{action}|{entity}|{entity_id}|{detail_s}"
    h = hashlib.sha256(payload.encode()).hexdigest()
    session.add(AuditLog(ts=ts, username=username, action=action, entity=entity, entity_id=str(entity_id),
                         detail=detail_s, prev_hash=prev, hash=h))


def verify_audit_chain(session: Session):
    prev = "GENESIS"
    for row in session.execute(select(AuditLog).order_by(AuditLog.id)).scalars():
        payload = f"{prev}|{row.ts.isoformat()}|{row.username}|{row.action}|{row.entity}|{row.entity_id}|{row.detail or ''}"
        if hashlib.sha256(payload.encode()).hexdigest() != row.hash or row.prev_hash != prev:
            return False, row.id
        prev = row.hash
    return True, None


# ---------------------------------------------------------------------------------------------
def next_number(session: Session, key: str, prefix: str, width: int = 6) -> str:
    seq = session.get(Sequence, key)
    if seq is None:
        seq = Sequence(key=key, value=0)
        session.add(seq)
        session.flush()
    seq.value += 1
    session.flush()
    return f"{prefix}-{seq.value:0{width}d}"


def account_by_code(session: Session, code: str, cache: dict = None) -> Account:
    if cache is not None and code in cache:
        return cache[code]
    acc = session.execute(select(Account).where(Account.code == code)).scalars().first()
    if acc is None:
        raise AccountingError(f"Unknown account {code}")
    if cache is not None:
        cache[code] = acc
    return acc


def is_period_locked(session: Session, d: date) -> bool:
    p = session.execute(select(Period).where(Period.year == d.year, Period.month == d.month)).scalars().first()
    return bool(p and p.locked)


def validate_lines(lines):
    if len(lines) < 2:
        raise AccountingError("A journal entry needs at least two lines.")
    td = tc = ZERO
    for ln in lines:
        d, c = q2(ln.get("debit", 0) or 0), q2(ln.get("credit", 0) or 0)
        if d < 0 or c < 0:
            raise AccountingError("Debit and credit must be non-negative.")
        if d > 0 and c > 0:
            raise AccountingError("A line cannot carry both debit and credit.")
        if d == 0 and c == 0:
            raise AccountingError("A line must carry an amount.")
        td += d
        tc += c
    if td != tc:
        raise AccountingError(f"Entry is not balanced: debits {td} <> credits {tc}.")
    return td


def create_entry(session: Session, *, date: date, description: str, lines: list, user: str = "system",
                 entry_type: str = "GENERAL", source: str = "MANUAL", source_ref: str = None,
                 post: bool = False, ref: str = None, _cache: dict = None, _cc_cache: dict = None):
    """Create a balanced journal entry. lines: dicts with account (code), debit, credit and optional
    cost_center (code), project_id, customer_id, supplier_id, bank_account_id, description."""
    total = validate_lines(lines)
    cache = _cache if _cache is not None else {}
    cc_cache = _cc_cache if _cc_cache is not None else {}
    if post and is_period_locked(session, date):
        raise AccountingError(f"Period {date.year}-{date.month:02d} is locked.")
    ref = ref or next_number(session, f"JE{date.year}", f"JE-{date.year}")
    entry = JournalEntry(ref=ref, date=date, description=description, entry_type=entry_type, source=source,
                         source_ref=source_ref, status="DRAFT", created_by=user, total=total)
    session.add(entry)
    for i, ln in enumerate(lines, 1):
        acc = account_by_code(session, ln["account"], cache)
        if not acc.active:
            raise AccountingError(f"Account {acc.code} is inactive.")
        ccid = ln.get("cost_center_id")
        if ln.get("cost_center"):
            code = ln["cost_center"]
            if code not in cc_cache:
                cc_cache[code] = session.execute(select(CostCenter).where(CostCenter.code == code)).scalars().first()
            ccid = cc_cache[code].id
        entry.lines.append(JournalLine(
            line_no=i, account_id=acc.id, debit=q2(ln.get("debit", 0) or 0), credit=q2(ln.get("credit", 0) or 0),
            description=ln.get("description"), cost_center_id=ccid, project_id=ln.get("project_id"),
            customer_id=ln.get("customer_id"), supplier_id=ln.get("supplier_id"),
            bank_account_id=ln.get("bank_account_id")))
    session.flush()
    audit(session, user, "CREATE", "JournalEntry", entry.ref, {"total": str(total), "source": source})
    if post:
        entry.status = "POSTED"
        entry.approved_by = entry.approved_by or user
        entry.posted_by = user
        entry.posted_at = datetime.utcnow()
        session.flush()
        audit(session, user, "POST", "JournalEntry", entry.ref, {"auto": True})
    return entry


# ---- workflow --------------------------------------------------------------------------------
def submit_entry(session, entry: JournalEntry, user: str):
    if entry.status not in ("DRAFT", "REJECTED"):
        raise AccountingError(f"Cannot submit an entry in status {entry.status}.")
    entry.status = "SUBMITTED"
    audit(session, user, "SUBMIT", "JournalEntry", entry.ref)


def required_roles(entry: JournalEntry):
    for limit, roles in APPROVAL_MATRIX:
        if entry.total <= limit:
            return roles
    return ["FINANCE_MANAGER"]


def approve_entry(session, entry: JournalEntry, user: str, role: str):
    if entry.status != "SUBMITTED":
        raise AccountingError("Only submitted entries can be approved.")
    if entry.created_by == user:
        raise AccountingError("Segregation of duties: the creator cannot approve their own entry.")
    if role not in required_roles(entry) and role != "SYSTEM_ADMIN_BLOCKED":
        raise AccountingError(f"Approval matrix: this amount needs one of {required_roles(entry)}.")
    entry.status = "APPROVED"
    entry.approved_by = user
    audit(session, user, "APPROVE", "JournalEntry", entry.ref)


def reject_entry(session, entry: JournalEntry, user: str, reason: str = ""):
    if entry.status != "SUBMITTED":
        raise AccountingError("Only submitted entries can be rejected.")
    entry.status = "REJECTED"
    audit(session, user, "REJECT", "JournalEntry", entry.ref, {"reason": reason})


def post_entry(session, entry: JournalEntry, user: str):
    if entry.status != "APPROVED":
        raise AccountingError("Only approved entries can be posted.")
    if entry.created_by == user:
        raise AccountingError("Segregation of duties: the creator cannot post their own entry.")
    if is_period_locked(session, entry.date):
        raise AccountingError(f"Period {entry.date.year}-{entry.date.month:02d} is locked.")
    validate_lines([{"debit": l.debit, "credit": l.credit} for l in entry.lines])
    entry.status = "POSTED"
    entry.posted_by = user
    entry.posted_at = datetime.utcnow()
    audit(session, user, "POST", "JournalEntry", entry.ref)


def reverse_entry(session, entry: JournalEntry, user: str, rev_date: date = None, reason: str = ""):
    if entry.status != "POSTED":
        raise AccountingError("Only posted entries can be reversed.")
    if entry.reversed_by_id:
        raise AccountingError("Entry is already reversed.")
    rev_date = rev_date or entry.date
    lines = []
    for l in entry.lines:
        lines.append({"account": l.account.code, "debit": l.credit, "credit": l.debit,
                      "description": f"Reversal of {entry.ref}", "cost_center_id": l.cost_center_id,
                      "project_id": l.project_id, "customer_id": l.customer_id,
                      "supplier_id": l.supplier_id, "bank_account_id": l.bank_account_id})
    new = create_entry(session, date=rev_date, description=f"Reversal of {entry.ref}: {reason}".strip(),
                       lines=lines, user=user, entry_type="REVERSAL", source="REVERSAL", source_ref=entry.ref,
                       post=True)
    new.reversal_of_id = entry.id
    entry.reversed_by_id = new.id
    audit(session, user, "REVERSE", "JournalEntry", entry.ref, {"reversal": new.ref})
    return new


def lock_period(session, year: int, month: int, user: str, lock: bool = True):
    p = session.execute(select(Period).where(Period.year == year, Period.month == month)).scalars().first()
    if p is None:
        p = Period(year=year, month=month)
        session.add(p)
    p.locked = lock
    p.locked_by = user if lock else None
    audit(session, user, "LOCK" if lock else "UNLOCK", "Period", f"{year}-{month:02d}")


# ---- closing ---------------------------------------------------------------------------------
def close_fiscal_year(session, year: int, user: str):
    """Post a closing entry transferring FY net result to Retained Earnings (3201)."""
    start, end = date(year, 1, 1), date(year, 12, 31)
    rows = session.execute(
        select(Account.code, Account.type, func.sum(JournalLine.debit), func.sum(JournalLine.credit))
        .join(JournalLine, JournalLine.account_id == Account.id)
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(JournalEntry.status == "POSTED", JournalEntry.date >= start, JournalEntry.date <= end,
               JournalEntry.entry_type != "CLOSING", Account.type.in_(PL_TYPES))
        .group_by(Account.code, Account.type)).all()
    lines, net = [], ZERO
    for code, typ, dr, cr in rows:
        bal = (dr or ZERO) - (cr or ZERO)
        if bal == 0:
            continue
        lines.append({"account": code, "debit": -bal if bal < 0 else 0, "credit": bal if bal > 0 else 0,
                      "description": f"Close {code} to retained earnings"})
        net += -bal  # credit-positive result
    if not lines:
        raise AccountingError("Nothing to close.")
    lines.append({"account": "3201", "debit": -net if net < 0 else 0, "credit": net if net > 0 else 0,
                  "description": f"FY{year} result transferred"})
    return create_entry(session, date=end, description=f"Year-end closing entry FY{year}", lines=lines,
                        user=user, entry_type="CLOSING", source="CLOSING", post=True)
