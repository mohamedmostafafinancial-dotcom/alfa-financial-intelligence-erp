"""Module J additions: tamper-evident security event log (hash chain + HMAC + DB triggers),
multi-level maker-checker, DB-level protection of posted journals, field encryption, failed-login
monitoring and PostgreSQL backup. Builds on app.security and app.p2.security2."""
import base64
import hashlib
import hmac
import json
import os
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select, text

from .. import models as m
from ..accounting import audit as audit_log
from ..security import SECRET_KEY, PERMISSIONS
from ..p2 import models as p2m
from . import models as t

D = Decimal
HMAC_KEY = (os.getenv("AUDIT_HMAC_KEY") or SECRET_KEY).encode()

PERMISSIONS.update({
    "audit.manage": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "INTERNAL_AUDITOR"],
    "audit.review": ["FINANCE_MANAGER", "INTERNAL_AUDITOR"],
    "cost.edit": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "CHIEF_ACCOUNTANT", "COST_CONTROLLER"],
    "tax.edit": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "CHIEF_ACCOUNTANT"],
    "bank.import": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "CHIEF_ACCOUNTANT", "ACCOUNTANT"],
    "bank.approve": ["FINANCE_MANAGER", "CHIEF_ACCOUNTANT"],
    "fpa.edit": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "COST_CONTROLLER"],
    "fpa.approve": ["FINANCE_MANAGER", "EXECUTIVE"],
    "policy.review": ["FINANCE_MANAGER", "INTERNAL_AUDITOR"],
    "security.admin": ["SYSTEM_ADMIN"],
    "dw.run": ["SYSTEM_ADMIN", "FINANCE_MANAGER"],
})


class SecurityError(Exception):
    pass


# ---- tamper-evident event log ---------------------------------------------------------------------------
def _digest(prev, ts, tenant, actor, event, entity, entity_id, detail):
    payload = "|".join([prev, ts.isoformat(), tenant or "", actor or "", event, entity or "", str(entity_id or ""), detail or ""])
    return hashlib.sha256(payload.encode()).hexdigest(), hmac.new(HMAC_KEY, payload.encode(), hashlib.sha256).hexdigest()


def log_event(session, actor, event, entity=None, entity_id=None, detail=None, tenant="default"):
    session.flush()
    last = session.execute(select(t.SecurityEvent).order_by(t.SecurityEvent.id.desc()).limit(1)).scalars().first()
    prev = last.hash if last else "GENESIS"
    ts = datetime.utcnow().replace(microsecond=0)   # microseconds dropped so the stored value round-trips exactly
    d = json.dumps(detail, default=str, ensure_ascii=False) if detail is not None else ""
    h, mac = _digest(prev, ts, tenant, actor, event, entity, entity_id, d)
    row = t.SecurityEvent(ts=ts, tenant_id=tenant, actor=actor, event=event, entity=entity, entity_id=str(entity_id) if entity_id is not None else None,
                          detail=d, prev_hash=prev, hash=h, hmac=mac)
    session.add(row)
    session.flush()
    return row


def verify_events(session, hmac_key: bytes = None):
    """Recompute the chain and every HMAC. Returns (ok, first_bad_id, reason)."""
    key = hmac_key or HMAC_KEY
    prev = "GENESIS"
    for r in session.execute(select(t.SecurityEvent).order_by(t.SecurityEvent.id)).scalars():
        payload = "|".join([prev, r.ts.isoformat(), r.tenant_id or "", r.actor or "", r.event, r.entity or "", str(r.entity_id or ""), r.detail or ""])
        if r.prev_hash != prev or hashlib.sha256(payload.encode()).hexdigest() != r.hash:
            return False, r.id, "hash chain broken"
        if not hmac.compare_digest(hmac.new(key, payload.encode(), hashlib.sha256).hexdigest(), r.hmac):
            return False, r.id, "hmac mismatch"
        prev = r.hash
    return True, None, None


# ---- database triggers (SQLite and PostgreSQL) ----------------------------------------------------------------
def install_db_guards(engine):
    """Append-only security events, and no update/delete of posted journal data at the database level
    (except the reversal link columns). Idempotent. ORM guards remain the first line; these catch raw SQL."""
    d = engine.dialect.name
    with engine.begin() as c:
        if d == "sqlite":
            stmts = [
                "CREATE TRIGGER IF NOT EXISTS p3_sec_no_update BEFORE UPDATE ON p3_security_events BEGIN SELECT RAISE(ABORT,'p3_security_events is append-only'); END",
                "CREATE TRIGGER IF NOT EXISTS p3_sec_no_delete BEFORE DELETE ON p3_security_events BEGIN SELECT RAISE(ABORT,'p3_security_events is append-only'); END",
                "CREATE TRIGGER IF NOT EXISTS p3_je_no_delete BEFORE DELETE ON journal_entries WHEN OLD.status='POSTED' BEGIN SELECT RAISE(ABORT,'posted journal entries cannot be deleted'); END",
                "CREATE TRIGGER IF NOT EXISTS p3_je_no_update BEFORE UPDATE ON journal_entries WHEN OLD.status='POSTED' AND (NEW.ref IS NOT OLD.ref OR NEW.date IS NOT OLD.date OR NEW.description IS NOT OLD.description OR NEW.total IS NOT OLD.total OR NEW.status IS NOT OLD.status OR NEW.entry_type IS NOT OLD.entry_type) BEGIN SELECT RAISE(ABORT,'posted journal entries are immutable'); END",
                "CREATE TRIGGER IF NOT EXISTS p3_jl_no_delete BEFORE DELETE ON journal_lines WHEN (SELECT status FROM journal_entries WHERE id=OLD.entry_id)='POSTED' BEGIN SELECT RAISE(ABORT,'lines of posted entries cannot be deleted'); END",
                "CREATE TRIGGER IF NOT EXISTS p3_jl_no_update BEFORE UPDATE ON journal_lines WHEN (SELECT status FROM journal_entries WHERE id=OLD.entry_id)='POSTED' BEGIN SELECT RAISE(ABORT,'lines of posted entries are immutable'); END",
            ]
            for s in stmts:
                c.execute(text(s))
        elif d == "postgresql":
            c.execute(text("""CREATE OR REPLACE FUNCTION p3_block() RETURNS trigger AS $$ BEGIN
              IF TG_TABLE_NAME = 'p3_security_events' THEN RAISE EXCEPTION 'p3_security_events is append-only'; END IF;
              IF TG_TABLE_NAME = 'journal_entries' THEN
                IF TG_OP = 'DELETE' AND OLD.status = 'POSTED' THEN RAISE EXCEPTION 'posted journal entries cannot be deleted'; END IF;
                IF TG_OP = 'UPDATE' AND OLD.status = 'POSTED' AND (NEW.ref IS DISTINCT FROM OLD.ref OR NEW.date IS DISTINCT FROM OLD.date OR NEW.description IS DISTINCT FROM OLD.description OR NEW.total IS DISTINCT FROM OLD.total OR NEW.status IS DISTINCT FROM OLD.status OR NEW.entry_type IS DISTINCT FROM OLD.entry_type) THEN RAISE EXCEPTION 'posted journal entries are immutable'; END IF;
                RETURN COALESCE(NEW, OLD);
              END IF;
              IF TG_TABLE_NAME = 'journal_lines' THEN
                IF (SELECT status FROM journal_entries WHERE id = OLD.entry_id) = 'POSTED' THEN RAISE EXCEPTION 'lines of posted entries are immutable'; END IF;
                RETURN COALESCE(NEW, OLD);
              END IF;
              RETURN COALESCE(NEW, OLD); END $$ LANGUAGE plpgsql"""))
            for name, tbl, ev in (("p3_sec_upd", "p3_security_events", "UPDATE"), ("p3_sec_del", "p3_security_events", "DELETE"),
                                  ("p3_je_upd", "journal_entries", "UPDATE"), ("p3_je_del", "journal_entries", "DELETE"),
                                  ("p3_jl_upd", "journal_lines", "UPDATE"), ("p3_jl_del", "journal_lines", "DELETE")):
                c.execute(text("DROP TRIGGER IF EXISTS %s ON %s" % (name, tbl)))
                c.execute(text("CREATE TRIGGER %s BEFORE %s ON %s FOR EACH ROW EXECUTE FUNCTION p3_block()" % (name, ev, tbl)))
    return d


# ---- maker-checker -----------------------------------------------------------------------------------------------
LEVELS = [(D("50000"), 1, ["CHIEF_ACCOUNTANT", "FINANCE_MANAGER"]), (D("500000"), 2, ["CHIEF_ACCOUNTANT", "FINANCE_MANAGER"]),
          (D("999999999999"), 3, ["FINANCE_MANAGER", "EXECUTIVE"])]
# Thresholds are configurable policy: pass `levels` to request() to override.
LEVEL_ROLES = {1: ["CHIEF_ACCOUNTANT", "FINANCE_MANAGER"], 2: ["FINANCE_MANAGER", "CHIEF_ACCOUNTANT"], 3: ["FINANCE_MANAGER", "EXECUTIVE"]}


def levels_for(amount, levels=None):
    for limit, n, _ in (levels or LEVELS):
        if D(str(amount)) <= limit:
            return n
    return 3


def request(session, kind, description, amount, maker, payload=None, levels=None, tenant="default"):
    r = t.MakerChecker(kind=kind, description=description, amount=D(str(amount)), maker=maker,
                       payload=json.dumps(payload, default=str) if payload is not None else None,
                       required_levels=levels_for(amount, levels), tenant_id=tenant)
    session.add(r)
    session.flush()
    log_event(session, maker, "MC_REQUEST", "p3_maker_checker", r.id, dict(kind=kind, amount=str(amount), levels=r.required_levels), tenant)
    return r


def decide(session, request_id, checker, role, approve=True):
    r = session.get(t.MakerChecker, request_id)
    if r.status != "PENDING":
        raise SecurityError("request is already %s" % r.status)
    if checker == r.maker:
        raise SecurityError("maker cannot approve their own request")
    steps = session.execute(select(t.MakerCheckerStep).where(t.MakerCheckerStep.request_id == r.id).order_by(t.MakerCheckerStep.level)).scalars().all()
    if checker in {s.checker for s in steps}:
        raise SecurityError("each approval level needs a different person")
    level = len(steps) + 1
    if role not in LEVEL_ROLES[level]:
        raise SecurityError("role %s cannot approve level %d" % (role, level))
    session.add(t.MakerCheckerStep(request_id=r.id, level=level, checker=checker, role=role,
                                   decision="APPROVE" if approve else "REJECT", tenant_id=r.tenant_id))
    if not approve:
        r.status = "REJECTED"
    elif level >= r.required_levels:
        r.status = "APPROVED"
    log_event(session, checker, "MC_APPROVE" if approve else "MC_REJECT", "p3_maker_checker", r.id, dict(level=level), r.tenant_id)
    session.flush()
    return r


def require_approved(session, request_id, kind):
    r = session.get(t.MakerChecker, request_id)
    if not r or r.status != "APPROVED" or r.kind != kind:
        raise SecurityError("an approved %s request is required" % kind)
    return r


# ---- duplicate posting check ------------------------------------------------------------------------------------------
def duplicate_postings(session):
    """Posted entries sharing (source, source_ref, date) with a non-empty source_ref, excluding reversals.
    Recurring sources legitimately reuse a source_ref every month, hence the date in the key."""
    q = (select(m.JournalEntry.source, m.JournalEntry.source_ref, m.JournalEntry.date, func.count(m.JournalEntry.id))
         .where(m.JournalEntry.status == "POSTED", m.JournalEntry.source_ref.isnot(None), m.JournalEntry.entry_type != "REVERSAL")
         .group_by(m.JournalEntry.source, m.JournalEntry.source_ref, m.JournalEntry.date).having(func.count(m.JournalEntry.id) > 1))
    return [dict(source=a, source_ref=b, date=str(d), count=c) for a, b, d, c in session.execute(q).all()]


def unbalanced_entries(session):
    q = (select(m.JournalEntry.ref, func.sum(m.JournalLine.debit), func.sum(m.JournalLine.credit))
         .join(m.JournalLine, m.JournalLine.entry_id == m.JournalEntry.id).where(m.JournalEntry.status == "POSTED")
         .group_by(m.JournalEntry.ref))
    return [r[0] for r in session.execute(q).all() if D(r[1] or 0) != D(r[2] or 0)]


# ---- encryption ---------------------------------------------------------------------------------------------------------
def _fernet():
    from cryptography.fernet import Fernet
    key = os.getenv("DATA_ENCRYPTION_KEY")
    if not key:
        raise SecurityError("DATA_ENCRYPTION_KEY is not set (generate with Fernet.generate_key()); refusing to use a default key")
    return Fernet(key.encode())


def encrypt_value(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt_value(token: str) -> str:
    return _fernet().decrypt(token.encode()).decode()


# ---- failed login monitoring ------------------------------------------------------------------------------------------------
def failed_login_report(session, since_minutes=60, threshold=3, now=None):
    now = now or datetime.utcnow()
    since = now - timedelta(minutes=since_minutes)
    q = (select(p2m.LoginAttempt.username, func.count(p2m.LoginAttempt.id)).where(p2m.LoginAttempt.success == False, p2m.LoginAttempt.at >= since)
         .group_by(p2m.LoginAttempt.username))
    rows = [dict(username=u, failures=n, flagged=n >= threshold) for u, n in session.execute(q).all()]
    return sorted(rows, key=lambda r: -r["failures"])


# ---- backup (PostgreSQL) ---------------------------------------------------------------------------------------------------------
def _libpq_url(url: str) -> str:
    """pg_dump/pg_restore take libpq URIs: strip a SQLAlchemy driver suffix such as postgresql+psycopg2://."""
    import re
    return re.sub(r"^postgresql\+\w+://", "postgresql://", url)


def pg_backup(database_url: str, dest_dir: str, pg_dump="pg_dump"):
    import subprocess
    database_url = _libpq_url(database_url)
    os.makedirs(dest_dir, exist_ok=True)
    out = os.path.join(dest_dir, "alfa_%s.dump" % datetime.utcnow().strftime("%Y%m%d_%H%M%S"))
    r = subprocess.run([pg_dump, "-Fc", "-f", out, database_url], capture_output=True, text=True)
    if r.returncode:
        raise SecurityError("pg_dump failed: " + r.stderr[-400:])
    h = hashlib.sha256(open(out, "rb").read()).hexdigest()
    return dict(file=out, sha256=h, bytes=os.path.getsize(out))


def pg_verify_restore(dump_file: str, scratch_url: str, pg_restore="pg_restore"):
    """Restore into a scratch database and return per-table row counts for comparison. Never restores into the live database."""
    import subprocess
    r = subprocess.run([pg_restore, "--no-owner", "--clean", "--if-exists", "-d", _libpq_url(scratch_url), dump_file], capture_output=True, text=True)
    from sqlalchemy import create_engine
    e = create_engine(scratch_url)
    with e.connect() as c:
        tabs = [x[0] for x in c.execute(text("select tablename from pg_tables where schemaname='public' order by 1"))]
        counts = {tb: c.execute(text('select count(*) from "%s"' % tb)).scalar() for tb in tabs}
    return dict(tables=len(tabs), counts=counts, restore_stderr=r.stderr[-300:])
