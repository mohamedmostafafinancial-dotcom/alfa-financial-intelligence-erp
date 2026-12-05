"""Unified posting service (v2.2.0). Every business module posts through here.

Guarantees: double entry (balanced, validated), mandatory source document reference (traceability),
duplicate prevention (one live entry per source+source_ref), period locking, approval workflow above a
threshold (maker-checker, creator cannot approve), reversal entries only (posted entries are never edited),
multi-currency conversion with rounding absorption.
"""
import os
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from .. import models as m
from ..accounting import (AccountingError, approve_entry, audit, create_entry, is_period_locked, post_entry,
                          q2, reverse_entry, submit_entry)
from . import models as t

D = Decimal
AUTO_POST_LIMIT = D(os.getenv("ALFA_AUTO_POST_LIMIT", "50000"))


class PostingError(AccountingError):
    pass


def _convert(session, lines, currency, rate, on):
    """lines in transaction currency -> SAR at `rate` (default: configured spot)."""
    if currency == "SAR":
        return lines, D(1)
    if rate is None:
        from ..p2 import fx
        rate = fx.cross_rate(session, currency, "SAR", on)
    rate = D(str(rate))
    if rate <= 0:
        raise PostingError("exchange rate must be positive")
    out = []
    for l in lines:
        n = dict(l)
        n["debit"] = q2(q2(l.get("debit", 0) or 0) * rate)
        n["credit"] = q2(q2(l.get("credit", 0) or 0) * rate)
        out.append(n)
    diff = sum(x["debit"] for x in out) - sum(x["credit"] for x in out)
    if diff:
        if abs(diff) > D("0.05"):
            raise PostingError("conversion rounding difference too large: %s" % diff)
        big = max(out, key=lambda x: x["debit"] + x["credit"])
        if big["debit"] > 0:
            big["debit"] -= diff
        else:
            big["credit"] += diff
    return out, rate


def post_source(session, *, source: str, source_ref: str, on: date, description: str, lines: list, user: str,
                currency: str = "SAR", rate=None, tenant="default", approval_limit=None, force_approval=False):
    """Create the accounting impact of a source document. Returns (entry, status) where status is
    POSTED or SUBMITTED (waiting for a different approver)."""
    if not source or not source_ref:
        raise PostingError("a source document type and reference are required")
    dup = session.execute(select(t.PostingKey).where(t.PostingKey.tenant_id == tenant, t.PostingKey.source == source,
                                                     t.PostingKey.source_ref == source_ref)).scalars().first()
    if dup:
        live = session.get(m.JournalEntry, dup.entry_id)
        if live is not None and live.reversed_by_id is None:
            raise PostingError("duplicate: %s %s is already posted as %s" % (source, source_ref, live.ref))
        session.delete(dup)
        session.flush()
    if is_period_locked(session, on):
        raise PostingError("period %d-%02d is locked" % (on.year, on.month))
    conv, used_rate = _convert(session, lines, currency, rate, on)
    desc = description if currency == "SAR" else "%s [%s @ %s]" % (description, currency, used_rate)
    entry = create_entry(session, date=on, description=desc, lines=conv, user=user, source=source,
                         source_ref=source_ref, post=False)
    limit = D(str(approval_limit)) if approval_limit is not None else AUTO_POST_LIMIT
    session.add(t.PostingKey(tenant_id=tenant, source=source, source_ref=source_ref, entry_id=entry.id))
    if force_approval or entry.total > limit:
        submit_entry(session, entry, user)
        status = "SUBMITTED"
    else:
        entry.status = "APPROVED"
        entry.approved_by = "auto"
        entry.status = "POSTED"
        entry.posted_by = user
        from datetime import datetime
        entry.posted_at = datetime.utcnow()
        audit(session, user, "POST", "JournalEntry", entry.ref, {"auto": True, "source": source})
        status = "POSTED"
    session.flush()
    return entry, status


def approve_and_post(session, entry_id: int, user: str, role: str):
    e = session.get(m.JournalEntry, entry_id)
    if e is None:
        raise PostingError("entry not found")
    approve_entry(session, e, user, role)
    # a second, distinct person posts: here the approver posts only if different from creator (enforced inside)
    post_entry(session, e, user)
    return e


def reverse(session, entry_id: int, user: str, reason: str, on: date = None, tenant="default"):
    e = session.get(m.JournalEntry, entry_id)
    if e is None:
        raise PostingError("entry not found")
    new = reverse_entry(session, e, user, rev_date=on, reason=reason)
    return new


def trace(session, entry_id: int):
    e = session.get(m.JournalEntry, entry_id)
    if e is None:
        raise PostingError("entry not found")
    docs = session.execute(select(m.Document).where(m.Document.entry_id == e.id)).scalars().all()
    return dict(entry=e.ref, date=str(e.date), status=e.status, source=e.source, source_ref=e.source_ref,
                total=str(e.total), created_by=e.created_by, approved_by=e.approved_by, posted_by=e.posted_by,
                reversed_by=e.reversed_by_id, reversal_of=e.reversal_of_id,
                documents=[dict(number=d.number, kind=d.kind, gross=str(d.gross)) for d in docs],
                lines=[dict(account=l.account.code, debit=str(l.debit), credit=str(l.credit)) for l in e.lines])


def post_payroll(session, *, period: str, user: str, tenant="default"):
    """Payroll run from the employee register: Dr salary expense / Cr accrued salaries. Source ref = period."""
    from sqlalchemy import func
    emps = session.execute(select(t.Employee).where(t.Employee.tenant_id == tenant, t.Employee.active == 1)).scalars().all()
    if not emps:
        raise PostingError("no active employees")
    y, mth = [int(x) for x in period.split("-")]
    gross = sum((D(e.basic) + D(e.housing or 0) + D(e.other_allow or 0) for e in emps), D(0))
    on = date(y, mth, 28)
    entry, status = post_source(session, source="PAYROLL_P4", source_ref=period, on=on,
                                description="Payroll %s (%d employees)" % (period, len(emps)),
                                lines=[dict(account="6101", debit=gross, description="Gross payroll"),
                                       dict(account="2103", credit=gross, description="Accrued salaries")],
                                user=user, tenant=tenant)
    run = t.PayrollRun(tenant_id=tenant, period=period, gross=gross, headcount=len(emps), entry_id=entry.id,
                       status=status)
    session.add(run)
    session.flush()
    return run


def complete_production(session, order_id: int, *, good_qty, material_actual, labor_hours, labor_rate,
                        machine_hours, machine_rate, overhead_rate_per_machine_hour=0, user: str, on: date,
                        tenant="default"):
    """Close a production order: Dr Finished goods 1304 / Cr Raw materials 1303, wages accrual 2103,
    overhead absorbed (credited to 5106 contra). Computes standard cost from the BOM and the variance."""
    o = session.get(t.ProductionOrder, order_id)
    if o is None or o.status != "OPEN":
        raise PostingError("production order is not open")
    bom = session.get(t.Bom, o.bom_id)
    comps = session.execute(select(t.BomLine).where(t.BomLine.bom_id == bom.id)).scalars().all()
    scale = D(str(o.planned_qty)) / D(str(bom.output_qty or 1))
    std_mat = sum((D(c.std_unit_cost) * D(str(c.qty)) * scale for c in comps), D(0))
    mat, labor = q2(material_actual), q2(D(str(labor_hours)) * D(str(labor_rate)))
    mach = q2(D(str(machine_hours)) * D(str(machine_rate)))
    oh = q2(D(str(machine_hours)) * D(str(overhead_rate_per_machine_hour)))
    total = mat + labor + mach + oh
    if total <= 0:
        raise PostingError("order has no cost")
    lines = [dict(account="1304", debit=total, description="Finished goods %s" % o.number),
             dict(account="1303", credit=mat, description="Materials issued")]
    if labor: lines.append(dict(account="2103", credit=labor, description="Direct labor"))
    if mach + oh: lines.append(dict(account="5106", credit=mach + oh, description="Machine and overhead absorbed"))
    entry, status = post_source(session, source="PRODUCTION", source_ref=o.number, on=on,
                                description="Production order %s completed" % o.number, lines=lines, user=user, tenant=tenant)
    o.good_qty, o.material_actual, o.labor_hours, o.labor_rate = good_qty, mat, labor_hours, labor_rate
    o.machine_hours, o.machine_rate, o.overhead_applied = machine_hours, machine_rate, oh
    o.total_cost, o.standard_cost, o.entry_id, o.status = total, q2(std_mat), entry.id, "COMPLETED"
    session.flush()
    return o
