"""Modules A (audit), B (costing), C (Saudi tax)."""
import json
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, select

from .. import models as m
from ..accounting import q2
from ..ledger import balances_by_account
from ..p3 import audit as au, costing as co, tax as tx
from ..p3 import models as t3
from ..p2 import compliance as c2
from . import models as t4
from .registry import (Action, Calc, F, Module, Resource, ValidationError, jsonable, like_filter, register, row)

D = Decimal
Z = D("0.00")


def _e(fn, *a, **k):
    """Run an engine call and turn its domain errors into validation errors the API reports as 400."""
    try:
        return fn(*a, **k)
    except (au.AuditError, co.CostError, tx.TaxError, ValueError, KeyError, ZeroDivisionError) as ex:
        raise ValidationError(str(ex))


# ============================================================================== A. AUDIT
def _eng_rows(s, q, f):
    out = []
    for e in s.execute(select(t3.AuditEngagement).order_by(t3.AuditEngagement.id.desc())).scalars():
        st = au.engagement_status(s, e.id)
        findings = s.execute(select(func.count()).select_from(t4.AuditFinding).where(
            t4.AuditFinding.engagement_id == e.id, t4.AuditFinding.status != "CLOSED")).scalar()
        r = row(e, ["id", "code", "client", "period_start", "period_end", "status", "benchmark", "overall_materiality",
                    "performance_materiality", "trivial_threshold"])
        r.update(procedures=st["total"], reviewed=st["by_status"].get("REVIEWED", 0), open_findings=findings)
        out.append(r)
    return like_filter(out, q, ["code", "client", "status"])


def _eng_create(s, u, d):
    e = _e(au.create_engagement, s, d["code"], d["client"], d["period_start"], d["period_end"], u,
           benchmark=d.get("benchmark"), benchmark_value=d.get("benchmark_value"))
    return row(e, ["id", "code", "status"])


def _eng_complete(s, u, rid, d):
    open_f = s.execute(select(func.count()).select_from(t4.AuditFinding).where(
        t4.AuditFinding.engagement_id == rid, t4.AuditFinding.status == "OPEN")).scalar()
    if open_f:
        raise ValidationError("%d finding(s) still have no management response" % open_f)
    return row(_e(au.complete_engagement, s, rid, u), ["id", "status"])


def _proc_rows(s, q, f):
    out = []
    for p in s.execute(select(t3.AuditProcedure).order_by(t3.AuditProcedure.id.desc())).scalars():
        ev = s.execute(select(func.count()).select_from(t3.AuditEvidence).where(t3.AuditEvidence.procedure_id == p.id)).scalar()
        links = [l.account_code for l in s.execute(select(t4.AuditWpLink).where(t4.AuditWpLink.procedure_id == p.id)).scalars()]
        notes = s.execute(select(func.count()).select_from(t4.AuditReviewNote).where(
            t4.AuditReviewNote.procedure_id == p.id, t4.AuditReviewNote.status == "OPEN")).scalar()
        r = row(p, ["id", "engagement_id", "working_paper_ref", "area", "kind", "description", "preparer", "reviewer", "status", "conclusion"])
        r.update(evidence=ev, gl_accounts=",".join(links), open_review_notes=notes)
        if f.get("engagement_id") and str(p.engagement_id) != str(f["engagement_id"]):
            continue
        out.append(r)
    return like_filter(out, q, ["working_paper_ref", "area", "description", "status", "gl_accounts"])


AREAS = ["LEAD_SCHEDULE", "TB_MAPPING", "GL_TESTING", "BANK_RECON", "RECEIVABLES", "PAYABLES", "INVENTORY", "FIXED_ASSETS",
         "REVENUE", "EXPENSES", "PAYROLL", "TAX"]


def _proc_create(s, u, d):
    p = _e(au.add_procedure, s, int(d["engagement_id"]), d["area"], d["description"], d["preparer"], d["reviewer"], kind=d["kind"])
    for code in [c.strip() for c in (d.get("gl_accounts") or "").split(",") if c.strip()]:
        if not s.execute(select(m.Account.id).where(m.Account.code == code)).first():
            raise ValidationError("GL account %s does not exist" % code)
        s.add(t4.AuditWpLink(procedure_id=p.id, account_code=code))
    s.flush()
    return row(p, ["id", "working_paper_ref", "status"])


def _ev_rows(s, q, f):
    return like_filter([row(e, ["id", "procedure_id", "kind", "description", "sha256", "uri", "added_by", "added_at"])
                        for e in s.execute(select(t3.AuditEvidence).order_by(t3.AuditEvidence.id.desc())).scalars()], q, ["description", "kind"])


def _ev_create(s, u, d):
    ev = _e(au.add_evidence, s, int(d["procedure_id"]), u, d["description"],
            content=(d.get("content") or "").encode() or None, uri=d.get("uri"), kind=d["kind"])
    return row(ev, ["id", "sha256"])


def _find_rows(s, q, f):
    return like_filter([row(x, ["id", "engagement_id", "title", "classification", "severity", "amount", "status", "management_response", "raised_by"])
                        for x in s.execute(select(t4.AuditFinding).order_by(t4.AuditFinding.id.desc())).scalars()], q, ["title", "classification", "severity", "status"])


def _find_create(s, u, d):
    x = t4.AuditFinding(engagement_id=int(d["engagement_id"]), title=d["title"], classification=d["classification"],
                        severity=d["severity"], amount=q2(d.get("amount") or 0), raised_by=u)
    if s.get(t3.AuditEngagement, x.engagement_id) is None:
        raise ValidationError("engagement not found")
    s.add(x)
    s.flush()
    return row(x, ["id", "status"])


def _find_respond(s, u, rid, d):
    x = s.get(t4.AuditFinding, rid)
    x.management_response, x.status = d["response"], "RESPONDED"
    s.flush()
    return row(x, ["id", "status"])


def _find_close(s, u, rid, d):
    x = s.get(t4.AuditFinding, rid)
    if x.status != "RESPONDED":
        raise ValidationError("a finding needs a management response before it can be closed")
    if x.raised_by == u:
        raise ValidationError("segregation of duties: the person who raised a finding cannot close it")
    x.status = "CLOSED"
    s.flush()
    return row(x, ["id", "status"])


def _adj_rows(s, q, f):
    return [row(x, ["id", "engagement_id", "account_code", "amount", "description", "status", "proposed_by"])
            for x in s.execute(select(t4.AuditAdjustment).order_by(t4.AuditAdjustment.id.desc())).scalars()]


def _adj_create(s, u, d):
    if not s.execute(select(m.Account.id).where(m.Account.code == d["account_code"])).first():
        raise ValidationError("GL account does not exist")
    x = t4.AuditAdjustment(engagement_id=int(d["engagement_id"]), account_code=d["account_code"], amount=q2(d["amount"]),
                           description=d.get("description"), proposed_by=u)
    s.add(x)
    s.flush()
    return row(x, ["id", "status"])


def _adj_decide(status):
    def fn(s, u, rid, d):
        x = s.get(t4.AuditAdjustment, rid)
        x.status = status
        s.flush()
        return row(x, ["id", "status"])
    return fn


def _note_rows(s, q, f):
    return [row(x, ["id", "procedure_id", "author", "note", "status"]) for x in
            s.execute(select(t4.AuditReviewNote).order_by(t4.AuditReviewNote.id.desc())).scalars()]


def _note_create(s, u, d):
    x = t4.AuditReviewNote(procedure_id=int(d["procedure_id"]), author=u, note=d["note"])
    s.add(x)
    s.flush()
    return row(x, ["id", "status"])


def _note_clear(s, u, rid, d):
    x = s.get(t4.AuditReviewNote, rid)
    x.status = "CLEARED"
    s.flush()
    return row(x, ["id", "status"])


def _conf_rows(s, q, f):
    return [row(c, ["id", "engagement_id", "kind", "counterparty", "book_amount", "confirmed_amount", "status", "sent_on", "received_on", "note"])
            for c in s.execute(select(t3.AuditConfirmation).order_by(t3.AuditConfirmation.id.desc())).scalars()]


def _conf_create(s, u, d):
    c = _e(au.add_confirmation, s, int(d["engagement_id"]), d["kind"], d["counterparty"], d["book_amount"], user=u)
    return row(c, ["id", "status"])


def _conf_record(s, u, rid, d):
    c = _e(au.record_confirmation, s, rid, d["confirmed_amount"], user=u, note=d.get("note"))
    return row(c, ["id", "status", "confirmed_amount"])


def _wp_action(fn_name):
    def fn(s, u, rid, d):
        if fn_name == "prepare":
            p = _e(au.prepare, s, rid, u, d["conclusion"])
        else:
            p = _e(au.review, s, rid, u, approve=(d.get("decision", "approve") == "approve"))
        return row(p, ["id", "status"])
    return fn


def _audit_dashboard(s):
    engs = _eng_rows(s, None, {})
    findings = s.execute(select(t4.AuditFinding)).scalars().all()
    procs = s.execute(select(t3.AuditProcedure)).scalars().all()
    reviewed = sum(1 for p in procs if p.status == "REVIEWED")
    missing_ev = [p.working_paper_ref for p in procs if not s.execute(select(func.count()).select_from(t3.AuditEvidence).where(t3.AuditEvidence.procedure_id == p.id)).scalar()]
    high = []
    for e in s.execute(select(t3.AuditEngagement)).scalars():
        if e.risk_json:
            high += [dict(engagement=e.code, **r) for r in json.loads(e.risk_json) if r.get("residual") == "HIGH"]
    return dict(cards=[dict(key="engagements", value=len(engs)),
                       dict(key="completion_pct", value=round(reviewed / len(procs) * 100, 1) if procs else 0),
                       dict(key="unresolved_findings", value=sum(1 for f in findings if f.status != "CLOSED")),
                       dict(key="missing_evidence", value=len(missing_ev)),
                       dict(key="awaiting_review", value=sum(1 for p in procs if p.status == "PREPARED"))],
                tables=[dict(key="engagements", rows=engs), dict(key="high_risk", rows=high),
                        dict(key="missing_evidence", rows=[dict(working_paper=w) for w in missing_ev])])


def _lead_schedule(s, engagement_id):
    """Lead schedule: for each GL account linked to a working paper, ledger balance + accepted audit adjustments."""
    eng = s.get(t3.AuditEngagement, int(engagement_id))
    if eng is None:
        raise ValidationError("engagement not found")
    bal = balances_by_account(s, upto=eng.period_end)
    links = s.execute(select(t4.AuditWpLink.account_code, t3.AuditProcedure.working_paper_ref).join(
        t3.AuditProcedure, t3.AuditProcedure.id == t4.AuditWpLink.procedure_id).where(
        t3.AuditProcedure.engagement_id == eng.id)).all()
    adj = {}
    for a in s.execute(select(t4.AuditAdjustment).where(t4.AuditAdjustment.engagement_id == eng.id, t4.AuditAdjustment.status == "ACCEPTED")).scalars():
        adj[a.account_code] = adj.get(a.account_code, Z) + D(a.amount)
    rows = []
    for code, wp in links:
        b = bal.get(code, ("", "", "", "", Z))
        rows.append(dict(working_paper=wp, account=code, name=b[0], ledger_balance=b[4], accepted_adjustments=adj.get(code, Z),
                         adjusted_balance=b[4] + adj.get(code, Z)))
    return rows


def _sample_from_ledger(s, d):
    """Sampling from real ledger lines of one GL account (MUS or attribute), recorded against a working paper."""
    code = d["account_code"]
    rows = s.execute(select(m.JournalLine.id, m.JournalEntry.ref, m.JournalLine.debit, m.JournalLine.credit)
                     .join(m.JournalEntry, m.JournalEntry.id == m.JournalLine.entry_id)
                     .join(m.Account, m.Account.id == m.JournalLine.account_id)
                     .where(m.Account.code == code, m.JournalEntry.status == "POSTED",
                            m.JournalEntry.date >= d["start"], m.JournalEntry.date <= d["end"])).all()
    items = [dict(id=r[0], ref=r[1], value=abs(D(r[2]) - D(r[3]))) for r in rows]
    if not items:
        raise ValidationError("no posted ledger lines for that account and period")
    pop_val = sum((i["value"] for i in items), Z)
    if d["method"] == "MUS":
        n = _e(au.mus_sample_size, pop_val, d["tolerable"], int(d["confidence"]))
        sel = _e(au.mus_select, items, min(n, len(items)), int(d["seed"]))
        picked = [i for i in items if i["id"] in set(sel["selected"])]
        out = dict(method="MUS", population=len(items), population_value=pop_val, sample_size=n, interval=sel["interval"],
                   coverage=sel["coverage"], selected=[dict(line_id=i["id"], entry=i["ref"], value=i["value"]) for i in picked])
    else:
        n = _e(au.attribute_sample_size, len(items), float(d["tolerable"]), 0.0, int(d["confidence"]))
        import random
        rnd = random.Random(int(d["seed"]))
        picked = rnd.sample(items, n)
        out = dict(method="ATTRIBUTE", population=len(items), population_value=pop_val, sample_size=n,
                   selected=[dict(line_id=i["id"], entry=i["ref"], value=i["value"]) for i in picked])
    if d.get("procedure_id"):
        s.add(t4.AuditSample(procedure_id=int(d["procedure_id"]), method=d["method"], population=len(items), population_value=pop_val,
                             sample_size=n, seed=int(d["seed"]), items_json=json.dumps(jsonable(out["selected"]))))
        s.flush()
    return out


def _report_prep(s, eid):
    eng = s.get(t3.AuditEngagement, int(eid))
    if eng is None:
        raise ValidationError("engagement not found")
    fs = s.execute(select(t4.AuditFinding).where(t4.AuditFinding.engagement_id == eng.id)).scalars().all()
    adj = s.execute(select(t4.AuditAdjustment).where(t4.AuditAdjustment.engagement_id == eng.id)).scalars().all()
    unadj = sum((abs(D(a.amount)) for a in adj if a.status == "WAIVED"), Z)
    mat = D(eng.overall_materiality or 0)
    opinion_basis = "No opinion is generated by the system. Uncorrected misstatements %s vs overall materiality %s: %s" % (
        unadj, mat, "below materiality" if unadj < mat else "ABOVE materiality - auditor judgement required")
    return dict(engagement=eng.code, client=eng.client, period=[str(eng.period_start), str(eng.period_end)],
                materiality=dict(overall=mat, performance=eng.performance_materiality, trivial=eng.trivial_threshold),
                findings=[dict(title=f.title, severity=f.severity, class_=f.classification, status=f.status, response=f.management_response) for f in fs],
                adjustments=[dict(account=a.account_code, amount=a.amount, status=a.status) for a in adj],
                uncorrected_misstatements=unadj, conclusion_basis=opinion_basis,
                procedures=au.engagement_status(s, eng.id), confirmations=au.confirmation_summary(s, eng.id)["exceptions"])


register(Module(
    "audit", "Financial Audit Management", "إدارة المراجعة المالية",
    resources=[
        Resource("engagements", "Engagements", "مهام المراجعة",
                 [F("code", en="Code", ar="الرمز"), F("client", en="Client", ar="العميل"), F("period_start", "date", "Period start", "بداية الفترة"),
                  F("period_end", "date", "Period end", "نهاية الفترة"),
                  F("benchmark", "select", "Materiality benchmark", "أساس الأهمية النسبية", required=False, options=sorted(au.BENCHMARK_PCT)),
                  F("benchmark_value", "number", "Benchmark value", "قيمة الأساس", required=False, min=0.01)],
                 _eng_rows, _eng_create, [Action("complete", "Complete", "إقفال", "approve", _eng_complete)]),
        Resource("procedures", "Working papers", "أوراق العمل",
                 [F("engagement_id", "number", "Engagement ID", "رقم المهمة", min=1), F("area", "select", "Area", "المجال", options=AREAS),
                  F("kind", "select", "Type", "النوع", options=["SUBSTANTIVE", "CONTROL", "ANALYTICAL", "CONFIRMATION", "INVENTORY", "ASSET"]),
                  F("description", "textarea", "Procedure", "الإجراء"), F("preparer", en="Preparer (username)", ar="المُعِد"),
                  F("reviewer", en="Reviewer (username)", ar="المراجع"), F("gl_accounts", en="GL accounts (comma separated)", ar="حسابات الأستاذ", required=False)],
                 _proc_rows, _proc_create,
                 [Action("prepare", "Mark prepared", "تم الإعداد", "edit", _wp_action("prepare"), [F("conclusion", "textarea", "Conclusion", "الخلاصة")]),
                  Action("review", "Review", "مراجعة", "approve", _wp_action("review"), [F("decision", "select", "Decision", "القرار", options=["approve", "return"])])],
                 filters=["engagement_id"]),
        Resource("evidence", "Evidence", "الأدلة",
                 [F("procedure_id", "number", "Working paper ID", "رقم ورقة العمل", min=1), F("kind", "select", "Kind", "النوع", options=["DOCUMENT", "CONFIRMATION", "COUNT", "OTHER"]),
                  F("description", en="Description", ar="الوصف"), F("content", "textarea", "Content to hash (optional)", "محتوى للتجزئة", required=False),
                  F("uri", en="Reference / URI", ar="مرجع", required=False)], _ev_rows, _ev_create),
        Resource("review_notes", "Review notes", "ملاحظات المراجعة",
                 [F("procedure_id", "number", "Working paper ID", "رقم ورقة العمل", min=1), F("note", "textarea", "Note", "الملاحظة")],
                 _note_rows, _note_create, [Action("clear", "Clear", "إغلاق", "edit", _note_clear)]),
        Resource("findings", "Findings", "الملاحظات والنتائج",
                 [F("engagement_id", "number", "Engagement ID", "رقم المهمة", min=1), F("title", en="Title", ar="العنوان"),
                  F("classification", "select", "Classification", "التصنيف", options=["MISSTATEMENT", "CONTROL_DEFICIENCY", "COMPLIANCE", "DISCLOSURE"]),
                  F("severity", "select", "Severity", "الخطورة", options=["LOW", "MEDIUM", "HIGH"]), F("amount", "number", "Amount", "المبلغ", required=False, min=0)],
                 _find_rows, _find_create,
                 [Action("respond", "Management response", "رد الإدارة", "edit", _find_respond, [F("response", "textarea", "Response", "الرد")]),
                  Action("close", "Close", "إغلاق", "approve", _find_close)]),
        Resource("adjustments", "Audit adjustments", "تسويات المراجعة",
                 [F("engagement_id", "number", "Engagement ID", "رقم المهمة", min=1), F("account_code", en="GL account", ar="حساب الأستاذ"),
                  F("amount", "number", "Amount (+/-)", "المبلغ (+/-)"), F("description", en="Description", ar="الوصف", required=False)],
                 _adj_rows, _adj_create,
                 [Action("accept", "Accept", "قبول", "approve", _adj_decide("ACCEPTED")), Action("waive", "Waive (uncorrected)", "إسقاط", "approve", _adj_decide("WAIVED"))]),
        Resource("confirmations", "Confirmations", "المصادقات",
                 [F("engagement_id", "number", "Engagement ID", "رقم المهمة", min=1), F("kind", "select", "Kind", "النوع", options=["BANK", "AR", "AP"]),
                  F("counterparty", en="Counterparty", ar="الطرف"), F("book_amount", "number", "Book amount", "المبلغ الدفتري")],
                 _conf_rows, _conf_create,
                 [Action("record", "Record reply", "تسجيل الرد", "edit", _conf_record, [F("confirmed_amount", "number", "Confirmed amount", "المبلغ المؤكد"), F("note", en="Note", ar="ملاحظة", required=False)])]),
    ],
    calcs=[
        Calc("materiality", "Materiality", "الأهمية النسبية", [F("benchmark", "select", "Benchmark", "الأساس", options=sorted(au.BENCHMARK_PCT)),
             F("benchmark_value", "number", "Benchmark value", "القيمة", min=0.01), F("pct", "number", "Percentage (optional, e.g. 0.01)", "النسبة", required=False)],
             lambda s, d: _e(au.materiality, d["benchmark"], d["benchmark_value"], d.get("pct")), "Overall = benchmark x %; performance = 75%; trivial = 5% of overall", "الإجمالي = الأساس × النسبة"),
        Calc("sample_ledger", "Sample from ledger (MUS / attribute)", "عينة من الأستاذ",
             [F("account_code", en="GL account", ar="الحساب"), F("start", "date", "From", "من"), F("end", "date", "To", "إلى"),
              F("method", "select", "Method", "الطريقة", options=["MUS", "ATTRIBUTE"]), F("tolerable", "number", "Tolerable misstatement (MUS: amount; attribute: rate e.g. 0.05)", "الحد المقبول", min=0.0001),
              F("confidence", "select", "Confidence %", "الثقة", options=[90, 95, 99], default="95"), F("seed", "number", "Random seed", "بذرة", default=1, required=False),
              F("procedure_id", "number", "Record on working paper ID (optional)", "تسجيل على ورقة", required=False)], _sample_from_ledger),
        Calc("lead_schedule", "Lead schedule", "الجدول الرئيسي", [F("engagement_id", "number", "Engagement ID", "رقم المهمة", min=1)],
             lambda s, d: dict(rows=_lead_schedule(s, d["engagement_id"]))),
        Calc("report_prep", "Audit report preparation", "إعداد تقرير المراجعة", [F("engagement_id", "number", "Engagement ID", "رقم المهمة", min=1)],
             lambda s, d: _report_prep(s, d["engagement_id"])),
        Calc("inventory_count", "Inventory count variance", "فروقات الجرد", [F("book_qty", "number", "Book qty", "الكمية الدفترية"), F("counted_qty", "number", "Counted qty", "الكمية المجرودة"), F("unit_cost", "number", "Unit cost", "تكلفة الوحدة")],
             lambda s, d: _e(au.inventory_count_variance, d["book_qty"], d["counted_qty"], d["unit_cost"])),
    ],
    dashboard=_audit_dashboard))


# ============================================================================== B. COSTING
def _bom_rows(s, q, f):
    out = []
    for b in s.execute(select(t4.Bom)).scalars():
        lines = s.execute(select(t4.BomLine).where(t4.BomLine.bom_id == b.id)).scalars().all()
        r = row(b, ["id", "product", "description", "output_qty"])
        r["std_material_cost"] = sum((D(l.std_unit_cost) * D(str(l.qty)) for l in lines), Z)
        r["components"] = len(lines)
        out.append(jsonable(r))
    return like_filter(out, q, ["product", "description"])


def _bom_create(s, u, d):
    b = t4.Bom(product=d["product"], description=d.get("description"), output_qty=float(d["output_qty"]))
    s.add(b)
    s.flush()
    for part in (d["components"] or "").split(";"):
        part = part.strip()
        if not part:
            continue
        try:
            name, qty, cost = [x.strip() for x in part.split(",")]
            s.add(t4.BomLine(bom_id=b.id, component=name, qty=float(qty), std_unit_cost=q2(cost)))
        except ValueError:
            raise ValidationError("components format: name,qty,unit_cost; name,qty,unit_cost")
    s.flush()
    return row(b, ["id", "product"])


def _po_rows(s, q, f):
    out = []
    for o in s.execute(select(t4.ProductionOrder).order_by(t4.ProductionOrder.id.desc())).scalars():
        r = row(o, ["id", "number", "bom_id", "planned_qty", "good_qty", "status", "material_actual", "total_cost", "standard_cost", "entry_id"])
        r["cost_per_unit"] = round(float(o.total_cost) / o.good_qty, 4) if o.good_qty else None
        out.append(r)
    return like_filter(out, q, ["number", "status"])


def _po_create(s, u, d):
    if s.get(t4.Bom, int(d["bom_id"])) is None:
        raise ValidationError("BOM not found")
    o = t4.ProductionOrder(number=d["number"], bom_id=int(d["bom_id"]), planned_qty=float(d["planned_qty"]), created_by=u)
    s.add(o)
    s.flush()
    return row(o, ["id", "number", "status"])


def _po_complete(s, u, rid, d):
    from .posting import complete_production, PostingError
    try:
        o = complete_production(s, rid, good_qty=float(d["good_qty"]), material_actual=d["material_actual"], labor_hours=float(d["labor_hours"]),
                                labor_rate=d["labor_rate"], machine_hours=float(d["machine_hours"]), machine_rate=d["machine_rate"],
                                overhead_rate_per_machine_hour=d.get("overhead_rate") or 0, user=u, on=d["date"])
    except Exception as ex:
        if type(ex).__name__ in ("PostingError", "AccountingError"):
            raise ValidationError(str(ex))
        raise
    return row(o, ["id", "status", "total_cost", "standard_cost", "entry_id"])


def _boq_rows(s, q, f):
    return like_filter([row(b, ["id", "project_id", "code", "description", "unit", "qty", "rate", "budget_cost"]) for b in s.execute(select(t3.BoqItem)).scalars()], q, ["code", "description"])


def _boq_create(s, u, d):
    if s.get(m.Project, int(d["project_id"])) is None:
        raise ValidationError("project not found")
    b = t3.BoqItem(project_id=int(d["project_id"]), code=d["code"], description=d.get("description"), unit=d.get("unit"),
                   qty=float(d["qty"]), rate=q2(d["rate"]), budget_cost=q2(d["budget_cost"]))
    s.add(b)
    s.flush()
    return row(b, ["id"])


def _ipc_rows(s, q, f):
    return [row(i, ["id", "project_id", "number", "date", "cumulative_work_done", "retention_pct", "advance_recovery", "status"]) for i in s.execute(select(t3.Ipc).order_by(t3.Ipc.project_id, t3.Ipc.number)).scalars()]


def _ipc_create(s, u, d):
    pid = int(d["project_id"])
    last = s.execute(select(t3.Ipc).where(t3.Ipc.project_id == pid).order_by(t3.Ipc.number.desc())).scalars().first()
    prev = D(last.cumulative_work_done) if last else Z
    calc = _e(co.ipc_calc, d["cumulative_work_done"], prev, d["retention_pct"], d.get("advance_recovery") or 0)
    i = t3.Ipc(project_id=pid, number=(last.number + 1) if last else 1, date=d["date"], cumulative_work_done=q2(d["cumulative_work_done"]),
               retention_pct=float(d["retention_pct"]), advance_recovery=q2(d.get("advance_recovery") or 0))
    s.add(i)
    s.flush()
    return dict(row(i, ["id", "number"]), **jsonable(calc))


def _vo_rows(s, q, f):
    return [row(v, ["id", "project_id", "code", "kind", "description", "value", "status"]) for v in s.execute(select(t3.VariationOrder)).scalars()]


def _vo_create(s, u, d):
    v = t3.VariationOrder(project_id=int(d["project_id"]), code=d["code"], kind=d["kind"], description=d.get("description"), value=q2(d["value"]))
    s.add(v)
    s.flush()
    return row(v, ["id", "status"])


def _vo_decide(status):
    def fn(s, u, rid, d):
        v = s.get(t3.VariationOrder, rid)
        v.status = status
        s.flush()
        return row(v, ["id", "status"])
    return fn


def _recipe_rows(s, q, f):
    out = []
    for r in s.execute(select(t3.Recipe)).scalars():
        try:
            c = co.recipe_cost_db(s, r.code)
        except Exception:
            c = {}
        out.append(jsonable(dict(row(r, ["id", "code", "name", "portions", "yield_loss_pct"]), cost_per_portion=c.get("cost_per_portion"))))
    return like_filter(out, q, ["code", "name"])


def _recipe_create(s, u, d):
    r = t3.Recipe(code=d["code"], name=d["name"], portions=float(d["portions"]), yield_loss_pct=float(d.get("yield_loss_pct") or 0))
    s.add(r)
    s.flush()
    for part in (d["ingredients"] or "").split(";"):
        if part.strip():
            try:
                n, qty, cost = [x.strip() for x in part.split(",")]
                s.add(t3.RecipeItem(recipe_id=r.id, ingredient=n, qty=float(qty), unit_cost=q2(cost)))
            except ValueError:
                raise ValidationError("ingredients format: name,qty,unit_cost; name,qty,unit_cost")
    s.flush()
    return jsonable(co.recipe_cost_db(s, r.code))


def _cost_rows(s, q, f):
    return like_filter([row(r, ["id", "domain", "object_ref", "category", "period", "qty", "amount", "entry_id", "note"]) for r in s.execute(select(t3.CostRecord).order_by(t3.CostRecord.id.desc()).limit(500)).scalars()], q, ["object_ref", "category", "domain"])


def _cost_create(s, u, d):
    e = s.execute(select(m.JournalEntry).where(m.JournalEntry.ref == d["entry_ref"])).scalars().first()
    if e is None:
        raise ValidationError("journal entry reference not found")
    r = _e(co.add_cost_record, s, d["domain"], d["object_ref"], d["category"], d["period"], d["amount"], e.id, float(d.get("qty") or 0), d.get("note"))
    return row(r, ["id", "entry_id"])


def _cost_dash(s):
    projects = []
    for p in s.execute(select(m.Project)).scalars():
        pos = co.project_position(s, p.id)
        projects.append(jsonable({k: pos[k] for k in ("project", "contract_value", "certified_to_date", "cost_to_date", "gross_profit_to_date", "margin_pct", "retention_held")}))
    pos_orders = s.execute(select(t4.ProductionOrder)).scalars().all()
    return dict(cards=[dict(key="projects", value=len(projects)), dict(key="production_orders", value=len(pos_orders)),
                       dict(key="open_orders", value=sum(1 for o in pos_orders if o.status == "OPEN")),
                       dict(key="unlinked_cost_records", value=len(co.unlinked_cost_records(s)))],
                tables=[dict(key="project_profitability", rows=projects)])


def _calc_wrap(fn, *names, **kw):
    return lambda s, d: jsonable(_e(fn, *[d[n] for n in names], **{k: d.get(v) for k, v in kw.items() if d.get(v) is not None}))


def _wht(s, d):
    out = jsonable(_e(tx.wht_calc, s, d["gross"], d["payment_type"], bool(d.get("resident")), d["on"], bool(d.get("grossed_up"))))
    unv = [k for k in tx.unverified_rates(s) if k.startswith("wht.")]
    out["rate_status"] = "UNVERIFIED" if unv else "VERIFIED"
    out["notice"] = ("Configured WHT rates have not been verified against current ZATCA/GAZT rules by a person (see Tax > Rates). "
                     "Do not rely on this figure for filing." if unv else "Rates verified by a named user in the rate register.")
    return out


N = lambda n, en, ar, **k: F(n, "number", en, ar, **k)
register(Module(
    "costing", "Advanced Cost Engineering", "هندسة التكاليف المتقدمة",
    resources=[
        Resource("boms", "Bills of material", "قوائم المواد", [F("product", en="Product", ar="المنتج"), F("description", en="Description", ar="الوصف", required=False),
                 N("output_qty", "Output qty", "كمية الإنتاج", min=0.0001), F("components", "textarea", "Components: name,qty,unit_cost; ...", "المكونات")], _bom_rows, _bom_create),
        Resource("production_orders", "Production orders", "أوامر الإنتاج", [F("number", en="Order no.", ar="رقم الأمر"), N("bom_id", "BOM ID", "رقم قائمة المواد", min=1), N("planned_qty", "Planned qty", "الكمية المخططة", min=0.0001)],
                 _po_rows, _po_create,
                 [Action("complete", "Complete and post", "إقفال وترحيل", "approve", _po_complete,
                         [F("date", "date", "Date", "التاريخ"), N("good_qty", "Good units", "الوحدات الجيدة", min=0.0001), N("material_actual", "Actual material cost", "تكلفة المواد الفعلية", min=0),
                          N("labor_hours", "Labor hours", "ساعات العمل", min=0), N("labor_rate", "Labor rate", "أجر الساعة", min=0), N("machine_hours", "Machine hours", "ساعات الآلة", min=0),
                          N("machine_rate", "Machine rate", "سعر ساعة الآلة", min=0), N("overhead_rate", "Overhead per machine hour", "تحميل غير مباشر", required=False, min=0)])]),
        Resource("boq", "BOQ items", "بنود جدول الكميات", [N("project_id", "Project ID", "رقم المشروع", min=1), F("code", en="Item code", ar="رمز البند"), F("description", en="Description", ar="الوصف", required=False),
                 F("unit", en="Unit", ar="الوحدة", required=False), N("qty", "Qty", "الكمية", min=0), N("rate", "Rate", "السعر", min=0), N("budget_cost", "Budget cost", "التكلفة المقدرة", min=0)], _boq_rows, _boq_create),
        Resource("ipcs", "IPCs (payment certificates)", "المستخلصات", [N("project_id", "Project ID", "رقم المشروع", min=1), F("date", "date", "Date", "التاريخ"),
                 N("cumulative_work_done", "Cumulative work done", "الأعمال المنفذة التراكمية", min=0), N("retention_pct", "Retention (e.g. 0.10)", "نسبة الاحتجاز", min=0), N("advance_recovery", "Advance recovery", "استرداد الدفعة المقدمة", required=False, min=0)],
                 _ipc_rows, _ipc_create),
        Resource("variations", "Variation orders and claims", "أوامر التغيير والمطالبات", [N("project_id", "Project ID", "رقم المشروع", min=1), F("code", en="Code", ar="الرمز"),
                 F("kind", "select", "Kind", "النوع", options=["VO", "CLAIM"]), F("description", en="Description", ar="الوصف", required=False), N("value", "Value", "القيمة")], _vo_rows, _vo_create,
                 [Action("approve", "Approve", "اعتماد", "approve", _vo_decide("APPROVED")), Action("reject", "Reject", "رفض", "approve", _vo_decide("REJECTED"))]),
        Resource("recipes", "Meal recipes", "وصفات الوجبات", [F("code", en="Code", ar="الرمز"), F("name", en="Name", ar="الاسم"), N("portions", "Portions", "عدد الحصص", min=1), N("yield_loss_pct", "Yield loss (0-0.5)", "فاقد", required=False, min=0),
                 F("ingredients", "textarea", "Ingredients: name,qty,unit_cost; ...", "المكونات")], _recipe_rows, _recipe_create),
        Resource("cost_records", "Cost records (ledger-linked)", "سجلات التكلفة المرتبطة بالأستاذ", [F("domain", "select", "Domain", "المجال", options=["MFG", "CONTRACT", "CATERING"]), F("object_ref", en="Product / project / contract", ar="المنتج/المشروع"),
                 F("category", en="Category", ar="الفئة"), F("period", en="Period YYYY-MM", ar="الفترة"), N("amount", "Amount", "المبلغ", min=0.01), N("qty", "Qty", "الكمية", required=False), F("entry_ref", en="Posted journal reference", ar="مرجع القيد"), F("note", en="Note", ar="ملاحظة", required=False)],
                 _cost_rows, _cost_create),
    ],
    calcs=[
        Calc("process_cost", "Process cost (normal/abnormal loss)", "تكلفة العملية", [N("total_cost", "Total cost", "التكلفة", min=0), N("input_qty", "Input qty", "المدخلات", min=0.0001), N("good_qty", "Good output", "المخرجات الجيدة", min=0), N("normal_loss_pct", "Normal loss (0.05)", "الفاقد الطبيعي", min=0)],
             _calc_wrap(co.process_cost, "total_cost", "input_qty", "good_qty", "normal_loss_pct")),
        Calc("variances", "Material and labor variances", "انحرافات المواد والعمالة", [N("actual_qty", "Actual qty", "الكمية الفعلية"), N("actual_price", "Actual price", "السعر الفعلي"), N("std_qty_allowed", "Std qty allowed", "الكمية المعيارية"), N("std_price", "Std price", "السعر المعياري"),
             N("actual_hours", "Actual hours", "ساعات فعلية", required=False), N("actual_rate", "Actual rate", "أجر فعلي", required=False), N("std_hours_allowed", "Std hours", "ساعات معيارية", required=False), N("std_rate", "Std rate", "أجر معياري", required=False)],
             _calc_wrap(co.standard_variances, "actual_qty", "actual_price", "std_qty_allowed", "std_price", actual_hours="actual_hours", actual_rate="actual_rate", std_hours_allowed="std_hours_allowed", std_rate="std_rate"),
             "Favourable variances are positive", "الانحراف الموجب = مناسب"),
        Calc("wip", "WIP equivalent units", "الوحدات المكافئة", [N("opening_wip_units", "Opening WIP units", "", min=0), N("opening_wip_cost", "Opening WIP cost", "", min=0), N("started_units", "Started units", "", min=0), N("completed_units", "Completed units", "", min=0), N("closing_wip_units", "Closing WIP units", "", min=0), N("closing_completion_pct", "Closing completion (0-1)", "", min=0), N("added_cost", "Cost added", "", min=0)],
             _calc_wrap(co.wip_equivalent_units, "opening_wip_units", "opening_wip_cost", "started_units", "completed_units", "closing_wip_units", "closing_completion_pct", "added_cost")),
        Calc("ipc", "IPC calculation", "حساب المستخلص", [N("cumulative_work_done", "Cumulative work", "", min=0), N("previous_cumulative", "Previous cumulative", "", min=0), N("retention_pct", "Retention", "", min=0), N("advance_recovery", "Advance recovery", "", required=False, min=0), N("vat_rate", "VAT rate (configured)", "", required=False)],
             _calc_wrap(co.ipc_calc, "cumulative_work_done", "previous_cumulative", "retention_pct", advance_recovery="advance_recovery", vat_rate="vat_rate")),
        Calc("catering", "Cost per meal / per pilgrim", "تكلفة الوجبة/الحاج", [N("direct_food", "Direct food", "", min=0), N("kitchen", "Central kitchen", "", min=0), N("cold_storage", "Cold storage", "", min=0), N("transport", "Transport", "", min=0), N("distribution", "Distribution", "", min=0), N("other", "Other", "", min=0), N("meals", "Meals", "", min=1), N("pilgrims", "Pilgrims", "", required=False, min=1)],
             _calc_wrap(co.catering_unit_costs, "direct_food", "kitchen", "cold_storage", "transport", "distribution", "other", "meals", "pilgrims")),
        Calc("waste", "Food wastage", "هدر الأغذية", [N("purchased_qty", "Purchased", "", min=0.0001), N("consumed_qty", "Consumed", "", min=0), N("waste_qty", "Waste", "", min=0), N("unit_cost", "Unit cost", "", min=0)],
             _calc_wrap(co.food_waste, "purchased_qty", "consumed_qty", "waste_qty", "unit_cost")),
        Calc("break_even", "Break-even and contribution", "نقطة التعادل", [N("price", "Price", "", min=0.01), N("variable_cost_per_unit", "Variable cost/unit", "", min=0), N("fixed_costs", "Fixed costs", "", min=0), N("target_profit", "Target profit", "", required=False, min=0), N("units", "Planned units", "", required=False, min=1)],
             lambda s, d: jsonable(dict(break_even=_e(co.break_even, d["price"], d["variable_cost_per_unit"], d["fixed_costs"], d.get("target_profit") or 0),
                                        **({"unit_economics": _e(co.unit_economics, d["price"], d["variable_cost_per_unit"], d["fixed_costs"], d["units"])} if d.get("units") else {})))),
        Calc("contract_profit", "Contract profitability", "ربحية العقد", [N("revenue", "Revenue", "", min=0), N("food", "Food cost", "", min=0), N("labor", "Labor", "", min=0), N("logistics", "Logistics", "", min=0), N("overhead", "Overhead", "", min=0)],
             lambda s, d: jsonable(_e(co.contract_profitability, d["revenue"], dict(food=d["food"], labor=d["labor"], logistics=d["logistics"], overhead=d["overhead"])))),
        Calc("project_position", "Project position (ledger-linked)", "مركز المشروع", [N("project_id", "Project ID", "رقم المشروع", min=1)], lambda s, d: jsonable(_e(co.project_position, s, int(d["project_id"])))),
        Calc("budget_vs_actual", "BOQ budget vs actual cost", "الموازنة مقابل الفعلي", [N("project_id", "Project ID", "رقم المشروع", min=1)], lambda s, d: jsonable(_e(co.boq_variance, s, int(d["project_id"])))),
    ],
    dashboard=_cost_dash))


# ============================================================================== C. TAX
def _rates(s, q, f):
    return [row(r, ["id", "key", "value", "effective_from", "source_note", "verified_by"]) for r in
            s.execute(select(t3.TaxConfig).order_by(t3.TaxConfig.key, t3.TaxConfig.effective_from.desc())).scalars()]


def _rate_create(s, u, d):
    _e(tx.set_rate, s, d["key"], d["value"], d["effective_from"], d["source_note"], u)
    return dict(ok=True)


def _rate_verify(s, u, rid, d):
    r = s.get(t3.TaxConfig, rid)
    _e(tx.verify_rate, s, r.key, r.effective_from, u)
    return dict(ok=True, verified_by=u)


def _zk_rows(s, q, f):
    return [row(z, ["id", "year", "status", "prepared_by", "reviewed_by", "document_ref", "result_json"]) for z in s.execute(select(t4.ZakatSchedule).order_by(t4.ZakatSchedule.id.desc())).scalars()]


def _zk_calc(s, d):
    pos = json.loads(d["positive_json"] or "{}")
    ded = json.loads(d["deductions_json"] or "{}")
    adj = json.loads(d.get("adjustments_json") or "{}")
    return jsonable(_e(tx.zakat_calc, pos, ded, d["adjusted_net_income"], d["rate"], adj))


def _zk_create(s, u, d):
    res = _zk_calc(s, d)
    z = t4.ZakatSchedule(year=int(d["year"]), inputs_json=json.dumps(jsonable(d), default=str), result_json=json.dumps(res), prepared_by=u, document_ref=d.get("document_ref"))
    s.add(z)
    s.flush()
    return dict(id=z.id, **res)


def _zk_review(s, u, rid, d):
    z = s.get(t4.ZakatSchedule, rid)
    if z.prepared_by == u:
        raise ValidationError("reviewer must differ from the preparer")
    if not z.document_ref:
        raise ValidationError("supporting documentation reference is required before review")
    z.status, z.reviewed_by = "REVIEWED", u
    s.flush()
    return dict(id=z.id, status=z.status)


def _sub_rows(s, q, f):
    return [row(x, ["id", "invoice_number", "mode", "status", "attempts", "last_error"]) for x in s.execute(select(t3.ZatcaSubmission).order_by(t3.ZatcaSubmission.id.desc()).limit(300)).scalars()]


def _sub_create(s, u, d):
    x = _e(tx.queue_submission, s, d["invoice_number"], d["mode"])
    return row(x, ["id", "status"])


def _sub_process(s, u, rid, d):
    """Runs the item through the local validator stub: SIMULATED, never a real ZATCA call."""
    from ..p2 import compliance as c2_
    sub = s.get(t3.ZatcaSubmission, rid)
    doc = s.execute(select(m.Document).where(m.Document.number == sub.invoice_number)).scalars().first()
    if doc is None:
        sub.status, sub.last_error, sub.attempts = "FAILED", "invoice not found in subledger", sub.attempts + 1
        s.flush()
        return row(sub, ["id", "status", "last_error"])
    cust = doc.customer
    xml = c2_.build_xml(doc.number, datetime.combine(doc.date, datetime.min.time()), "ALFA Integrated Services Company (demo)", "300000000000003",
                        (cust.name_en if cust else "Customer"), D(doc.net), D(doc.vat), D(doc.gross))
    done = tx.process_queue(s, tx.SandboxStub(), lambda n: xml)
    return dict(mode="SIMULATED (local validator, not ZATCA)", results=done)


def _conn_rows(s, q, f):
    return [row(c, ["id", "environment", "base_url", "credential_ref", "onboarded", "notes"]) for c in s.execute(select(t3.ZatcaConnection)).scalars()]


def _conn_create(s, u, d):
    if d.get("credential_ref") and any(ch in d["credential_ref"] for ch in (" ", "=")) and len(d["credential_ref"]) > 60:
        raise ValidationError("store a reference name only, never a secret")
    c = t3.ZatcaConnection(environment=d["environment"], base_url=d.get("base_url"), credential_ref=d.get("credential_ref"), notes=d.get("notes"), onboarded=False)
    s.add(c)
    s.flush()
    return row(c, ["id", "environment"])


def _wht_report(s, d):
    pays = json.loads(d["payments_json"])
    for p in pays:
        p["date"] = date.fromisoformat(p.get("date") or p.get("on"))
        p["resident"] = bool(p.get("resident"))
    return jsonable(_e(tx.wht_monthly_report, pays, s))


def _vat_ret(s, d):
    from . import vat as v4
    r = _e(tx.vat_return, s, d["start"], d["end"])
    r["exceptions"] = _e(tx.vat_exceptions, s, d["start"], d["end"])[:50]
    r["subledger_to_gl"] = v4.vat_reconciliation(s, d["end"])
    return jsonable(r)


def _tax_dash(s):
    unv = tx.unverified_rates(s)
    zc = tx.connection_status(s)
    subs = s.execute(select(t3.ZatcaSubmission.status, func.count()).group_by(t3.ZatcaSubmission.status)).all()
    return dict(cards=[dict(key="unverified_rates", value=len(unv)), dict(key="zatca_production_certified", value=False),
                       dict(key="zatca_environment", value=zc.get("environment", "NOT CONFIGURED")), dict(key="queued_or_failed", value=sum(c for st, c in subs if st in ("QUEUED", "FAILED", "REJECTED")))],
                tables=[dict(key="unverified_rates", rows=[dict(key=k) for k in unv]),
                        dict(key="integration_status", rows=[dict(status=k, count=v) for k, v in subs])])


register(Module(
    "tax", "Saudi Tax Intelligence", "الذكاء الضريبي السعودي",
    resources=[
        Resource("rates", "Tax rates (effective-dated)", "النسب الضريبية", [F("key", "select", "Key", "المفتاح", options=[d[0] for d in tx.DEFAULTS]), F("value", en="Value (decimal)", ar="القيمة"), F("effective_from", "date", "Effective from", "ساري من"), F("source_note", "textarea", "Official source reference", "مرجع المصدر الرسمي")],
                 _rates, _rate_create, [Action("verify", "Mark verified against official source", "تأكيد المطابقة للمصدر الرسمي", "approve", _rate_verify)]),
        Resource("zakat", "Zakat schedules", "جداول الزكاة", [F("year", "number", "Year", "السنة", min=2000), F("positive_json", "textarea", "Zakat base additions (JSON {name: amount})", "إضافات الوعاء"), F("deductions_json", "textarea", "Deductions (JSON)", "الحسومات"),
                 F("adjustments_json", "textarea", "Adjustments (JSON)", "التعديلات", required=False), F("adjusted_net_income", "number", "Adjusted net income", "صافي الدخل المعدل"), F("rate", "number", "Zakat rate (configured, verify)", "نسبة الزكاة", min=0), F("document_ref", en="Supporting document reference", ar="مرجع المستند", required=False)],
                 _zk_rows, _zk_create, [Action("review", "Review", "مراجعة", "approve", _zk_review)]),
        Resource("zatca_queue", "ZATCA submission queue", "طابور الإرسال", [F("invoice_number", en="Invoice number", ar="رقم الفاتورة"), F("mode", "select", "Mode", "النمط", options=["CLEARANCE", "REPORTING"])], _sub_rows, _sub_create,
                 [Action("simulate", "Run local validation (SIMULATED)", "تشغيل محاكاة محلية", "edit", _sub_process)]),
        Resource("zatca_connection", "ZATCA API configuration", "إعداد الربط", [F("environment", "select", "Environment", "البيئة", options=["SIMULATION", "SANDBOX", "PRODUCTION"]), F("base_url", en="Base URL", ar="الرابط", required=False), F("credential_ref", en="Credential reference name (no secrets)", ar="اسم مرجع الاعتماد", required=False), F("notes", en="Notes", ar="ملاحظات", required=False)], _conn_rows, _conn_create),
    ],
    calcs=[
        Calc("vat_return", "VAT return + subledger/GL reconciliation", "إقرار القيمة المضافة والتسوية", [F("start", "date", "From", "من"), F("end", "date", "To", "إلى")], _vat_ret),
        Calc("invoice_validation", "Tax invoice validation", "التحقق من الفاتورة الضريبية", [F("number", en="Number", ar="الرقم"), F("seller_vat", en="Seller VAT no.", ar="الرقم الضريبي للبائع"), F("net", "number", "Net", "الصافي"), F("vat", "number", "VAT", "الضريبة"), F("gross", "number", "Gross", "الإجمالي"), F("date", "date", "Date", "التاريخ"), F("vat_rate", "number", "VAT rate", "نسبة الضريبة")],
             lambda s, d: dict(issues=_e(tx.validate_tax_invoice, jsonable(d), d["vat_rate"]))),
        Calc("xml_validation", "ZATCA XML validation (local rules)", "التحقق من XML", [F("xml", "textarea", "Invoice XML", "XML")], lambda s, d: dict(issues=c2.validate_xml(d["xml"]), scope="local structural checks only, not a ZATCA verdict")),
        Calc("qr_validation", "ZATCA QR (TLV) decode and check", "فحص رمز QR", [F("qr", "textarea", "Base64 QR", "QR"), F("xml", "textarea", "Invoice XML (optional)", "XML", required=False)],
             lambda s, d: dict(decoded=c2.tlv_decode(d["qr"]), issues=c2.validate_qr(d["qr"], d.get("xml") or ""))),
        Calc("zakat", "Zakat calculation", "حساب الزكاة", [F("positive_json", "textarea", "Additions JSON", "الإضافات"), F("deductions_json", "textarea", "Deductions JSON", "الحسومات"), F("adjustments_json", "textarea", "Adjustments JSON", "التعديلات", required=False), F("adjusted_net_income", "number", "Adjusted net income", ""), F("rate", "number", "Rate", "", min=0)], _zk_calc),
        Calc("wht", "WHT calculation", "ضريبة الاستقطاع", [F("gross", "number", "Gross payment", "", min=0.01), F("payment_type", en="Payment type", ar="نوع الدفعة"), F("resident", "bool", "Resident vendor", "مورد مقيم", required=False), F("on", "date", "Payment date", "التاريخ"), F("grossed_up", "bool", "Grossed up", "", required=False)],
             lambda s, d: _wht(s, d)),
        Calc("wht_monthly", "WHT monthly report", "تقرير الاستقطاع الشهري", [F("payments_json", "textarea", "Payments JSON list [{gross,payment_type,resident,on,vendor}]", "")], _wht_report),
    ],
    dashboard=_tax_dash))
