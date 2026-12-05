"""Module A: audit engagement management.

Pure calculation helpers (materiality, risk, sampling) plus DB-backed engagement workflow:
preparer/reviewer separation, evidence hashing, confirmation tracking and an audit trail written
through the existing hash-chained audit log (accounting.audit)."""
import hashlib
import json
import math
import random
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select

from ..accounting import audit as audit_log
from . import models as t

D = Decimal
BENCHMARK_PCT = {"PBT": (D("0.05"), "5% of profit before tax"),
                 "REVENUE": (D("0.005"), "0.5% of revenue"),
                 "ASSETS": (D("0.01"), "1% of total assets"),
                 "EQUITY": (D("0.01"), "1% of equity")}
# These percentages are common practice ASSUMPTIONS, not a regulatory requirement: the engagement
# partner must be able to override them (pct argument) and document the reason.


def q2(x):
    return D(str(x)).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def materiality(benchmark: str, benchmark_value, pct=None, pm_ratio=D("0.75"), trivial_ratio=D("0.05")):
    benchmark = benchmark.upper()
    if benchmark not in BENCHMARK_PCT:
        raise ValueError("benchmark must be one of %s" % ", ".join(BENCHMARK_PCT))
    v = D(str(benchmark_value))
    if v <= 0:
        raise ValueError("benchmark value must be positive")
    p = D(str(pct)) if pct is not None else BENCHMARK_PCT[benchmark][0]
    if not (D("0") < p <= D("0.10")):
        raise ValueError("materiality percentage outside 0-10%")
    overall = q2(v * p)
    pm = q2(overall * D(str(pm_ratio)))
    return dict(benchmark=benchmark, benchmark_value=q2(v), pct=p, overall=overall,
                performance=pm, trivial=q2(overall * D(str(trivial_ratio))),
                basis=BENCHMARK_PCT[benchmark][1] if pct is None else "user-specified %s" % p)


RISK_LEVELS = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}


def risk_assessment(rows: list):
    """rows: [{area, inherent, control, ...}] -> adds residual risk = inherent x control risk
    (1-3 each) and the planned approach. Documented simplification of the audit risk model."""
    out = []
    for r in rows:
        i, c = RISK_LEVELS[r["inherent"].upper()], RISK_LEVELS[r["control"].upper()]
        score = i * c
        level = "HIGH" if score >= 6 else "MEDIUM" if score >= 3 else "LOW"
        approach = {"HIGH": "Extensive substantive testing, low sampling risk, senior review",
                    "MEDIUM": "Combined control and substantive testing",
                    "LOW": "Analytical procedures and limited testing"}[level]
        out.append(dict(r, score=score, residual=level, approach=approach))
    return out


# ---- sampling ---------------------------------------------------------------------------------------
# Confidence factors for MUS (Poisson, zero expected misstatement), reliability factor table.
RELIABILITY = {90: 2.31, 95: 3.00, 97: 3.51, 99: 4.61}


def mus_sample_size(population_value, tolerable_misstatement, confidence=95, expected_misstatement=0):
    if confidence not in RELIABILITY:
        raise ValueError("confidence must be one of %s" % sorted(RELIABILITY))
    tm = D(str(tolerable_misstatement))
    if tm <= 0:
        raise ValueError("tolerable misstatement must be positive")
    eff = tm - D(str(expected_misstatement))
    if eff <= 0:
        raise ValueError("expected misstatement must be below tolerable misstatement")
    return int(math.ceil(float(D(str(population_value)) * D(str(RELIABILITY[confidence])) / eff)))


def mus_select(items: list, n: int, seed=1):
    """Systematic monetary-unit selection with a seeded random start. items: [{id, value}].
    Items larger than the sampling interval are always selected. Reproducible for a given seed."""
    pos = [it for it in items if D(str(it["value"])) > 0]
    total = sum((D(str(i["value"])) for i in pos), D("0"))
    if n <= 0 or not pos:
        return dict(interval=None, selected=[], coverage=D("0"))
    interval = total / n
    rnd = random.Random(seed)
    start = D(str(rnd.random())) * interval
    picks, cum, nxt = [], D("0"), start
    for it in pos:
        v = D(str(it["value"]))
        lo, hi = cum, cum + v
        hit = False
        while nxt < hi:
            if nxt >= lo:
                hit = True
            nxt += interval
        if hit or v >= interval:
            picks.append(it["id"])
        cum = hi
    covered = sum((D(str(i["value"])) for i in pos if i["id"] in picks), D("0"))
    return dict(interval=q2(interval), start=q2(start), selected=picks, coverage=q2(covered / total))


def attribute_sample_size(population, tolerable_rate=0.05, expected_rate=0.0, confidence=95):
    """Binomial attribute sampling with finite-population correction."""
    z = {90: 1.2816, 95: 1.6449, 99: 2.3263}[confidence]    # one-sided
    tr, er = tolerable_rate, expected_rate
    if er >= tr:
        raise ValueError("expected deviation rate must be below the tolerable rate")
    n0 = (z * z * er * (1 - er) + 0) / ((tr - er) ** 2) if er > 0 else math.log(1 - confidence / 100) / math.log(1 - tr)
    n = n0 if er == 0 else (z * math.sqrt(tr * (1 - tr)) / (tr - er)) ** 2
    n = math.ceil(n)
    return min(population, math.ceil(n / (1 + n / population)))


def evaluate_mus(selected_misstatements: list, interval, population_value, tolerable):
    """Projected misstatement = sum(tainting x interval); conclusion vs tolerable (simplified: no
    upper-limit precision gap widening)."""
    proj = D("0")
    for book, audited in selected_misstatements:
        book, audited = D(str(book)), D(str(audited))
        if book > D(str(interval)):
            proj += book - audited
        else:
            proj += ((book - audited) / book) * D(str(interval)) if book else D("0")
    proj = q2(proj)
    return dict(projected_misstatement=proj, tolerable=q2(tolerable),
                conclusion="ACCEPT" if proj <= D(str(tolerable)) else "REJECT_OR_EXTEND")


# ---- engagement workflow ------------------------------------------------------------------------
class AuditError(Exception):
    pass


def create_engagement(session, code, client, start: date, end: date, user, tenant="default",
                      benchmark=None, benchmark_value=None, pct=None, risks=None):
    if end <= start:
        raise AuditError("period end must be after start")
    e = t.AuditEngagement(code=code, client=client, period_start=start, period_end=end,
                          created_by=user, tenant_id=tenant)
    if benchmark:
        m = materiality(benchmark, benchmark_value, pct)
        e.benchmark, e.benchmark_value = m["benchmark"], m["benchmark_value"]
        e.overall_materiality, e.performance_materiality, e.trivial_threshold = m["overall"], m["performance"], m["trivial"]
    if risks:
        e.risk_json = json.dumps(risk_assessment(risks), ensure_ascii=False)
    session.add(e)
    session.flush()
    audit_log(session, user, "AUDIT_ENGAGEMENT_CREATE", "p3_audit_engagement", e.id, dict(code=code))
    return e


def add_procedure(session, engagement_id, area, description, preparer, reviewer, kind="SUBSTANTIVE",
                  assertion=None, tenant="default"):
    if preparer == reviewer:
        raise AuditError("preparer and reviewer must be different people")
    p = t.AuditProcedure(engagement_id=engagement_id, area=area, description=description, preparer=preparer,
                         reviewer=reviewer, kind=kind, assertion=assertion, tenant_id=tenant,
                         working_paper_ref="WP-%d-%03d" % (engagement_id, (session.query(t.AuditProcedure).filter_by(engagement_id=engagement_id).count() + 1)))
    session.add(p)
    session.flush()
    audit_log(session, preparer, "AUDIT_PROCEDURE_ADD", "p3_audit_procedure", p.id, dict(area=area))
    return p


def add_evidence(session, procedure_id, user, description, content: bytes = None, uri=None, kind="DOCUMENT", tenant="default"):
    h = hashlib.sha256(content).hexdigest() if content is not None else None
    ev = t.AuditEvidence(procedure_id=procedure_id, kind=kind, description=description, sha256=h, uri=uri,
                         added_by=user, tenant_id=tenant)
    session.add(ev)
    session.flush()
    audit_log(session, user, "AUDIT_EVIDENCE_ADD", "p3_audit_evidence", ev.id, dict(sha256=h))
    return ev


def prepare(session, procedure_id, user, conclusion):
    p = session.get(t.AuditProcedure, procedure_id)
    if user != p.preparer:
        raise AuditError("only the assigned preparer can mark a procedure prepared")
    n = session.query(t.AuditEvidence).filter_by(procedure_id=procedure_id).count()
    if n == 0:
        raise AuditError("evidence is required before a procedure can be prepared")
    p.status, p.conclusion, p.prepared_at = "PREPARED", conclusion, datetime.utcnow()
    audit_log(session, user, "AUDIT_PROCEDURE_PREPARED", "p3_audit_procedure", p.id, dict(conclusion=conclusion))
    return p


def review(session, procedure_id, user, approve=True):
    p = session.get(t.AuditProcedure, procedure_id)
    if p.status != "PREPARED":
        raise AuditError("procedure must be PREPARED before review")
    if user != p.reviewer:
        raise AuditError("only the assigned reviewer can review")
    if user == p.preparer:
        raise AuditError("reviewer cannot be the preparer")
    p.status = "REVIEWED" if approve else "IN_PROGRESS"
    p.reviewed_at = datetime.utcnow()
    audit_log(session, user, "AUDIT_PROCEDURE_REVIEWED" if approve else "AUDIT_PROCEDURE_RETURNED", "p3_audit_procedure", p.id)
    return p


def add_confirmation(session, engagement_id, kind, counterparty, book_amount, sent_on=None, tenant="default", user="system"):
    if kind not in ("BANK", "AR", "AP"):
        raise AuditError("kind must be BANK, AR or AP")
    c = t.AuditConfirmation(engagement_id=engagement_id, kind=kind, counterparty=counterparty,
                            book_amount=q2(book_amount), sent_on=sent_on or date.today(), tenant_id=tenant)
    session.add(c)
    session.flush()
    audit_log(session, user, "AUDIT_CONFIRMATION_SENT", "p3_audit_confirmation", c.id, dict(kind=kind))
    return c


def record_confirmation(session, confirmation_id, confirmed_amount, received_on=None, user="system", note=None):
    c = session.get(t.AuditConfirmation, confirmation_id)
    c.confirmed_amount, c.received_on, c.note = q2(confirmed_amount), received_on or date.today(), note
    c.status = "RECEIVED" if c.confirmed_amount == c.book_amount else "EXCEPTION"
    audit_log(session, user, "AUDIT_CONFIRMATION_" + c.status, "p3_audit_confirmation", c.id,
              dict(difference=str(c.confirmed_amount - c.book_amount)))
    return c


def confirmation_summary(session, engagement_id):
    rows = session.execute(select(t.AuditConfirmation).where(t.AuditConfirmation.engagement_id == engagement_id)).scalars().all()
    out = []
    for c in rows:
        diff = (c.confirmed_amount - c.book_amount) if c.confirmed_amount is not None else None
        out.append(dict(id=c.id, kind=c.kind, counterparty=c.counterparty, book=c.book_amount,
                        confirmed=c.confirmed_amount, difference=diff, status=c.status))
    return dict(rows=out, outstanding=sum(1 for r in out if r["status"] == "SENT"),
                exceptions=sum(1 for r in out if r["status"] == "EXCEPTION"))


def inventory_count_variance(book_qty, counted_qty, unit_cost, tolerance_pct=0.01):
    book, counted, uc = D(str(book_qty)), D(str(counted_qty)), D(str(unit_cost))
    diff = counted - book
    return dict(qty_difference=diff, value_difference=q2(diff * uc),
                within_tolerance=(abs(diff) <= book * D(str(tolerance_pct))) if book else diff == 0)


def asset_verification(register_rows: list, verified_ids: set):
    """register_rows: [{id, nbv}] ; reports unverified assets and the NBV they represent."""
    un = [r for r in register_rows if r["id"] not in verified_ids]
    nbv = sum((D(str(r["nbv"])) for r in un), D("0"))
    return dict(unverified=[r["id"] for r in un], unverified_nbv=q2(nbv),
                coverage=q2(D(1) - (nbv / sum((D(str(r["nbv"])) for r in register_rows), D("0")))) if register_rows else D("0"))


def engagement_status(session, engagement_id):
    procs = session.execute(select(t.AuditProcedure).where(t.AuditProcedure.engagement_id == engagement_id)).scalars().all()
    by = {}
    for p in procs:
        by[p.status] = by.get(p.status, 0) + 1
    total = len(procs)
    return dict(total=total, by_status=by, complete=total > 0 and by.get("REVIEWED", 0) == total)


def complete_engagement(session, engagement_id, user):
    s = engagement_status(session, engagement_id)
    if not s["complete"]:
        raise AuditError("all procedures must be reviewed before completion")
    e = session.get(t.AuditEngagement, engagement_id)
    e.status = "COMPLETED"
    audit_log(session, user, "AUDIT_ENGAGEMENT_COMPLETED", "p3_audit_engagement", e.id)
    return e


def trail(session, engagement_id):
    """Audit trail rows for this engagement from the hash-chained log."""
    from ..models import AuditLog
    pids = [p.id for p in session.execute(select(t.AuditProcedure.id).where(t.AuditProcedure.engagement_id == engagement_id))]
    q = select(AuditLog).where(AuditLog.action.like("AUDIT_%")).order_by(AuditLog.id)
    rows = session.execute(q).scalars().all()
    keep = {str(engagement_id)} | {str(i) for i in pids}
    return [dict(ts=str(r.ts), user=r.username, action=r.action, entity_id=r.entity_id) for r in rows
            if r.entity in ("p3_audit_engagement",) and r.entity_id == str(engagement_id)
            or r.entity == "p3_audit_procedure" and r.entity_id in keep]
