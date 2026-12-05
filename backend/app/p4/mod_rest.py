"""Modules D (control), E (FP&A), F (CFO), G (IFRS), H (valuation), I (advisory), J (group), K (treasury), L (data warehouse)."""
import json
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, select

from .. import models as m
from ..accounting import q2
from ..ledger import monthly_series
from ..p2 import group as g2, ifrs as if2, models as p2m, treasury as tr2
from ..p3 import advisory, control as ct, dw, fpa, ifrs3, kpi, models as t3, valuation as va
from . import models as t4
from .mod_audit_cost_tax import _e, D, Z, N
from .registry import Action, Calc, F, Module, Resource, ValidationError, jsonable, like_filter, register, row


def _num(v, as_float):
    from decimal import Decimal
    return float(v) if as_float and isinstance(v, Decimal) else v


def _w(fn, *names, **opt):
    """Wrap an engine. The valuation engines are float based, so Decimal form values are converted for them."""
    fl = fn.__module__.endswith("valuation")
    def run(s, d):
        out = jsonable(_e(fn, *[_num(d[n], fl) for n in names], **{k: _num(d.get(v), fl) for k, v in opt.items() if d.get(v) is not None}))
        return out if isinstance(out, dict) else dict(value=out)
    return run


def _j(text, default=None):
    if text in (None, ""):
        return default
    try:
        return json.loads(text)
    except ValueError:
        raise ValidationError("invalid JSON input")


# ============================================================================ D. CONTROL
def _ba_opts(s):
    return [b.id for b in s.execute(select(m.BankAccount)).scalars()]


def _batch_rows(s, q, f):
    return [row(b, ["id", "bank_account_id", "filename", "lines_new", "lines_duplicate", "status", "imported_by", "approved_by"]) for b in s.execute(select(t3.BankImportBatch).order_by(t3.BankImportBatch.id.desc())).scalars()]


def _batch_create(s, u, d):
    b = _e(ct.import_statement, s, int(d["bank_account_id"]), d["content"].encode(), d["filename"], u)
    return row(b, ["id", "lines_new", "lines_duplicate", "status"])


def _batch_match(s, u, rid, d):
    b = s.get(t3.BankImportBatch, rid)
    return jsonable(_e(ct.auto_match, s, b.bank_account_id, int(d.get("window_days") or 3)))


def _batch_approve(s, u, rid, d):
    return jsonable(_e(ct.approve_reconciliation, s, rid, u, d["as_of"], d["statement_closing_balance"]))


def _unmatched(s, d):
    return jsonable(ct.unmatched_report(s, int(d["bank_account_id"]), d["as_of"]))


def _recon(s, d):
    return jsonable(_e(ct.reconciliation, s, int(d["bank_account_id"]), d["as_of"], d["statement_closing_balance"]))


def _inv_val(s, d):
    return jsonable(_e(ct.item_valuation_from_db, s, d["sku"], d["method"]))


def _wc(s, d):
    f = kpi.figures(s, int(d["year"]))
    return jsonable(_e(ct.working_capital, f["receivables"], f["inventory"], f["payables"], f["revenue"], f["direct_costs"],
                       f["current_assets"], f["current_liabilities"], f["cash"]))


def _ctl_dash(s):
    as_of = date(2025, 12, 31)
    ar = ct.ar_aging(s, as_of)
    ap = ct.ap_aging(s, as_of)
    dups = ct.duplicate_invoices(s)
    return dict(cards=[dict(key="customers_over_limit", value=sum(1 for r in ar if r["over_limit"])), dict(key="ar_overdue_total", value=float(sum((r["overdue"] for r in ar), Z))),
                       dict(key="duplicate_invoice_groups", value=len(dups)), dict(key="bank_batches", value=s.execute(select(func.count()).select_from(t3.BankImportBatch)).scalar())],
                tables=[dict(key="ar_aging", rows=jsonable([dict(customer=r["customer"], total=r["total"], overdue=r["overdue"], over_limit=r["over_limit"]) for r in ar])),
                        dict(key="overdue_alerts", rows=jsonable(ct.overdue_alerts(s, as_of)[:25]))])


register(Module(
    "control", "Financial Control Center", "مركز الرقابة المالية",
    resources=[Resource("bank_batches", "Bank statement imports", "كشوف البنوك المستوردة", [N("bank_account_id", "Bank account ID", "رقم الحساب البنكي", min=1), F("filename", en="File name (.csv/.xlsx)", ar="اسم الملف"),
                        F("content", "textarea", "CSV content: date,description,amount,reference", "محتوى CSV")], _batch_rows, _batch_create,
                        [Action("auto_match", "Auto-match", "مطابقة تلقائية", "edit", _batch_match, [N("window_days", "Window days", "أيام", required=False, min=0)]),
                         Action("approve", "Approve reconciliation", "اعتماد التسوية", "approve", _batch_approve, [F("as_of", "date", "As of", "حتى"), N("statement_closing_balance", "Statement closing balance", "رصيد الكشف")])])],
    calcs=[Calc("reconciliation", "Bank reconciliation", "التسوية البنكية", [N("bank_account_id", "Bank account ID", "", min=1), F("as_of", "date", "As of", "حتى"), N("statement_closing_balance", "Statement closing balance", "")], _recon),
           Calc("unmatched", "Unmatched items", "بنود غير مطابقة", [N("bank_account_id", "Bank account ID", "", min=1), F("as_of", "date", "As of", "")], _unmatched),
           Calc("ar_aging", "AR aging", "أعمار الذمم المدينة", [F("as_of", "date", "As of", "")], lambda s, d: dict(rows=jsonable(ct.ar_aging(s, d["as_of"])))),
           Calc("collection_forecast", "Collection forecast", "توقع التحصيل", [F("as_of", "date", "As of", "")], lambda s, d: jsonable(ct.collection_forecast(s, d["as_of"]))),
           Calc("ap_aging", "AP aging", "أعمار الذمم الدائنة", [F("as_of", "date", "As of", "")], lambda s, d: dict(rows=jsonable(ct.ap_aging(s, d["as_of"])))),
           Calc("duplicates", "Duplicate supplier invoices", "فواتير مكررة", [], lambda s, d: dict(rows=jsonable(ct.duplicate_invoices(s)))),
           Calc("payment_proposal", "Payment proposal (nothing is paid)", "اقتراح مدفوعات", [F("as_of", "date", "As of", ""), N("cash_available", "Cash available", "", min=0)], lambda s, d: jsonable(_e(ct.payment_proposal, s, d["as_of"], d["cash_available"]))),
           Calc("inventory_valuation", "Inventory valuation (FIFO / weighted)", "تقييم المخزون", [F("sku", en="SKU", ar="الصنف"), F("method", "select", "Method", "الطريقة", options=["FIFO", "WAVG"])], _inv_val),
           Calc("working_capital", "Working capital from ledger", "رأس المال العامل", [N("year", "Year", "", min=2000)], _wc)],
    dashboard=_ctl_dash))


# ============================================================================ E. FP&A
def _ver_rows(s, q, f):
    out = []
    for v in s.execute(select(t3.BudgetVersion).order_by(t3.BudgetVersion.id.desc())).scalars():
        tot = sum((sum(x, Z) for x in fpa.version_totals(s, v.id).values()), Z)
        out.append(jsonable(dict(row(v, ["id", "name", "kind", "year", "version", "status", "reason", "created_by", "approved_by"]), total=tot)))
    return like_filter(out, q, ["name", "status", "kind"])


def _ver_create(s, u, d):
    lines = _j(d["lines_json"], [])
    if not lines:
        raise ValidationError("at least one budget line is required")
    v = _e(fpa.create_version, s, d["name"], d["kind"], int(d["year"]), lines, u, d.get("reason"))
    return row(v, ["id", "version", "status"])


def _ver_approve(s, u, rid, d):
    return row(_e(fpa.approve_version, s, rid, u), ["id", "status"])


def _vn_rows(s, q, f):
    return [row(n, ["id", "version_id", "account_code", "month", "explanation", "author"]) for n in s.execute(select(t3.VarianceNote).order_by(t3.VarianceNote.id.desc())).scalars()]


def _vn_create(s, u, d):
    n = _e(fpa.add_variance_note, s, int(d["version_id"]), d["account_code"], d["explanation"], u, month=int(d["month"]) if d.get("month") else None)
    return row(n, ["id"])


def _actual_by_account(s, year):
    out = {}
    for mth in range(12):
        pass
    from ..ledger import balances_by_account
    bal = balances_by_account(s, upto=date(year, 12, 31), since=date(year, 1, 1))
    return {c: abs(v[4]) for c, v in bal.items() if v[2] in ("REVENUE", "COST_OF_REVENUE", "OPEX", "OTHER_INCOME", "FINANCE_COST", "ZAKAT_TAX")}


def _avp(s, d):
    v = s.get(t3.BudgetVersion, int(d["version_id"]))
    if v is None:
        raise ValidationError("budget version not found")
    plan = {a: sum(x, Z) for a, x in fpa.version_totals(s, v.id).items()}
    act = _actual_by_account(s, v.year)
    codes = sorted(set(plan) | set(act))
    pa = {c: plan.get(c, Z) for c in codes}
    aa = {c: act.get(c, Z) for c in codes}
    fav = {c: (c.startswith("4") or c.startswith("7")) for c in codes}      # revenue/other income: higher is favourable
    notes = {n.account_code: n.explanation for n in s.execute(select(t3.VarianceNote).where(t3.VarianceNote.version_id == v.id)).scalars()}
    res = _e(fpa.variance, aa, pa, fav, float(d.get("materiality_pct") or 0.05))
    for r in res["rows"]:
        r["explanation"] = notes.get(r.get("key") or r.get("account"))
    return jsonable(dict(version=dict(name=v.name, version=v.version, status=v.status, year=v.year), **res))


def _fpa_dash(s):
    vs = s.execute(select(t3.BudgetVersion)).scalars().all()
    return dict(cards=[dict(key="versions", value=len(vs)), dict(key="approved", value=sum(1 for v in vs if v.status == "APPROVED")),
                       dict(key="drafts_awaiting_approval", value=sum(1 for v in vs if v.status == "DRAFT"))], tables=[dict(key="versions", rows=_ver_rows(s, None, {}))])


MONTHS = lambda n, p: [F("%s%d" % (p, i), "number", "%s %d" % (n, i), "", required=False) for i in range(1, 13)]


def _months(d, p):
    arr = [D(str(d.get("%s%d" % (p, i)) or 0)) for i in range(1, 13)]
    return arr


register(Module(
    "fpa", "Financial Planning & Analysis", "التخطيط والتحليل المالي",
    resources=[Resource("versions", "Budget / forecast versions", "نسخ الموازنة والتوقعات", [F("name", en="Name", ar="الاسم"), F("kind", "select", "Kind", "النوع", options=["ANNUAL", "ROLLING", "FORECAST"]), N("year", "Year", "السنة", min=2000),
                        F("reason", en="Revision reason", ar="سبب المراجعة", required=False), F("lines_json", "textarea", "Lines JSON [{account_code, month, amount, department?}]", "البنود")], _ver_rows, _ver_create,
                        [Action("approve", "Approve", "اعتماد", "approve", _ver_approve)]),
               Resource("variance_notes", "Variance explanations", "تفسيرات الانحرافات", [N("version_id", "Version ID", "رقم النسخة", min=1), F("account_code", en="Account", ar="الحساب"), N("month", "Month", "الشهر", required=False, min=1), F("explanation", "textarea", "Explanation", "التفسير")], _vn_rows, _vn_create)],
    calcs=[Calc("actual_vs_budget", "Actual vs budget (ledger vs approved version)", "الفعلي مقابل الموازنة", [N("version_id", "Version ID", "", min=1), N("materiality_pct", "Materiality %", "", required=False, min=0)], _avp),
           Calc("scenarios", "Scenarios (base / optimistic / pessimistic / custom)", "السيناريوهات", [N("revenue", "Revenue", "", min=0), N("variable_cost", "Variable cost", "", min=0), N("fixed_cost", "Fixed cost", "", min=0), F("custom_json", "textarea", "Custom drivers JSON (optional)", "", required=False)],
                lambda s, d: jsonable(_e(fpa.scenario_set, dict(revenue=d["revenue"], variable_cost=d["variable_cost"], fixed_cost=d["fixed_cost"]), _j(d.get("custom_json"))))),
           Calc("rolling_forecast", "Rolling forecast", "التوقع المتجدد", MONTHS("Actual m", "a") + MONTHS("Plan m", "p") + [N("horizon", "Horizon", "", required=False, min=1)],
                lambda s, d: dict(forecast=jsonable(_e(fpa.rolling_forecast, _months(d, "a"), _months(d, "p"), int(d.get("horizon") or 12))))),
           Calc("cash_flow_forecast", "Cash flow forecast", "توقع التدفق النقدي", [N("opening_cash", "Opening cash", ""), F("receipts_json", "textarea", "Receipts JSON list", ""), F("payments_json", "textarea", "Payments JSON list", "")],
                lambda s, d: jsonable(_e(fpa.cash_flow_forecast, d["opening_cash"], _j(d["receipts_json"], []), _j(d["payments_json"], [])))),
           Calc("working_capital_forecast", "Working capital forecast", "توقع رأس المال العامل", [F("revenue_json", "textarea", "Monthly revenue JSON list", ""), N("dso", "DSO", "", min=0), N("dpo", "DPO", "", min=0), N("dio", "DIO", "", min=0), N("cogs_ratio", "COGS ratio", "", min=0)],
                lambda s, d: jsonable(_e(fpa.working_capital_forecast, _j(d["revenue_json"], []), d["dso"], d["dpo"], d["dio"], d["cogs_ratio"]))),
           Calc("payroll_forecast", "Payroll budget", "موازنة الرواتب", [F("headcount_json", "textarea", "Headcount per month JSON list", ""), N("avg_monthly_cost", "Avg monthly cost", "", min=0), N("raise_pct", "Raise %", "", required=False, min=0), N("raise_month", "Raise month", "", required=False, min=1)],
                lambda s, d: jsonable(_e(fpa.payroll_forecast, _j(d["headcount_json"], []), d["avg_monthly_cost"], float(d.get("raise_pct") or 0), int(d["raise_month"]) if d.get("raise_month") else None))),
           Calc("capex_plan", "CAPEX budget", "موازنة رأس المال", [F("items_json", "textarea", "Items JSON [{month, amount, life_years?}]", "")], lambda s, d: jsonable(_e(fpa.capex_plan, _j(d["items_json"], []))))],
    dashboard=_fpa_dash))


# ============================================================================ F. CFO
def _months_pl(s, year):
    rev = monthly_series(s, "41", year, "c")
    dc = monthly_series(s, "51", year, "d")
    ox = monthly_series(s, "61", year, "d")
    dp = monthly_series(s, "69", year, "d")
    out = []
    for i in range(12):
        gp = rev[i] - dc[i]
        ebitda = gp - ox[i]
        out.append(dict(month=i + 1, revenue=rev[i], gross_profit=gp, ebitda=ebitda, ebit=ebitda - dp[i]))
    return out


def _cfo_dash(s, year=2025):
    f = kpi.figures(s, year)
    k = kpi.extended(f)
    mp = _months_pl(s, year)
    q = [dict(quarter="Q%d" % (i + 1), revenue=sum((x["revenue"] for x in mp[i * 3:i * 3 + 3]), Z), ebitda=sum((x["ebitda"] for x in mp[i * 3:i * 3 + 3]), Z)) for i in range(4)]
    prev = None
    try:
        prev = kpi.figures(s, year - 1)
        if not prev["revenue"]:
            prev = None
    except Exception:
        prev = None
    ann = [dict(year=year, revenue=f["revenue"], net_profit=f["net_profit"])]
    if prev:
        ann.insert(0, dict(year=year - 1, revenue=prev["revenue"], net_profit=prev["net_profit"]))
    from .integrity import run as integ
    return jsonable(dict(period="FY%d (1 Jan - 31 Dec %d), posted ledger entries, SAR" % (year, year), figures=f, kpis=k, health=kpi.health_score(k),
                         alerts=kpi.alerts_and_recommendations(k), monthly=mp, quarterly=q, annual=ann,
                         methodology=kpi.METHODOLOGY, integrity=[dict(check=c["check"], ok=c["ok"]) for c in integ(s, year)["checks"]]))


def _cfo_dash_wrap(s):
    d = _cfo_dash(s)
    kv = d["kpis"]
    cards = []
    for key in ("revenue", "gross_profit", "ebitda", "net_profit", "cash", "total_assets", "equity"):
        if key in d["figures"]:
            cards.append(dict(key=key, value=d["figures"][key]))
    for key in ("current_ratio", "quick_ratio", "dso", "dio", "dpo", "ccc", "debt_to_equity", "interest_cover"):
        if key in kv:
            v = kv[key]
            cards.append(dict(key=key, value=v.get("value") if isinstance(v, dict) else v))
    return dict(cards=cards, tables=[dict(key="monthly", rows=d["monthly"]), dict(key="quarterly", rows=d["quarterly"]), dict(key="annual", rows=d["annual"]),
                                     dict(key="alerts", rows=[dict(alert=str(a)) for a in d["alerts"]] if isinstance(d["alerts"], list) else []),
                                     dict(key="integrity", rows=d["integrity"])], extra=d)


register(Module("cfo", "CFO Intelligence Dashboard", "لوحة ذكاء المدير المالي", resources=[],
                calcs=[Calc("kpi_drill", "KPI drill-down to ledger lines", "تفصيل المؤشر", [F("key", en="KPI key", ar="المؤشر"), N("year", "Year", "", min=2000)], lambda s, d: jsonable(_e(kpi.drill_down, s, d["key"], int(d["year"])))),
                       Calc("dashboard", "Full dashboard for a year", "لوحة السنة", [N("year", "Year", "", min=2000)], lambda s, d: _cfo_dash(s, int(d["year"])))],
                dashboard=_cfo_dash_wrap))


# ============================================================================ G. IFRS
def _pol_rows(s, q, f):
    return [row(p, ["id", "standard", "key", "value", "version", "effective_from", "proposed_by", "approved_by", "rationale"]) for p in s.execute(select(t3.PolicyVersion).order_by(t3.PolicyVersion.id.desc())).scalars()]


def _pol_create(s, u, d):
    return row(_e(ifrs3.propose_policy, s, d["standard"], d["key"], d["value"], d["effective_from"], u, d["rationale"]), ["id", "version"])


def _pol_review(s, u, rid, d):
    return row(_e(ifrs3.review_policy, s, rid, u), ["id", "approved_by"])


def _reval_rows(s, q, f):
    return [row(r, ["id", "asset_id", "date", "carrying_before", "fair_value", "surplus_to_oci", "loss_to_pl", "reversal_to_pl", "entry_id"]) for r in s.execute(select(t3.Revaluation).order_by(t3.Revaluation.id.desc())).scalars()]


def _reval_create(s, u, d):
    return jsonable(_e(ifrs3.revaluation_journal, s, int(d["asset_id"]), d["as_of"], d["fair_value"], u))


STD = {"ifrs15": if2.ifrs15, "ifrs16": if2.ifrs16, "ifrs9": if2.ifrs9, "ias2": if2.ias2, "ias16": if2.ias16, "ias36": if2.ias36, "ias37": if2.ias37, "ias12": if2.ias12}
STD_J = {"ifrs15": if2.ifrs15_journal, "ifrs16": if2.ifrs16_journals, "ifrs9": if2.ecl_journal, "ias2": if2.ias2_journal, "ias36": if2.ias36_journal, "ias37": if2.ias37_journal, "ias12": if2.ias12_journal}


def _std_report(s, d):
    return jsonable(_e(STD[d["standard"]], s, d["as_of"]))


def _std_journal(s, d):
    from .posting import PostingError
    fn = STD_J.get(d["standard"])
    if not fn:
        raise ValidationError("no journal engine for this standard")
    # journals created by the p2 engines are idempotent per tag; period lock errors surface as validation errors
    try:
        return jsonable(fn(s, d["as_of"], user=d["_user"]))
    except Exception as ex:
        if type(ex).__name__ in ("AccountingError", "P2Error", "PostingError"):
            raise ValidationError(str(ex))
        raise


def _ifrs_dash(s):
    pols = s.execute(select(t3.PolicyVersion)).scalars().all()
    return dict(cards=[dict(key="policies_pending_review", value=sum(1 for p in pols if not p.approved_by)), dict(key="leases", value=s.execute(select(func.count()).select_from(p2m.Lease)).scalar()),
                       dict(key="ifrs15_contracts", value=s.execute(select(func.count()).select_from(p2m.Ifrs15Contract)).scalar()), dict(key="revaluations", value=s.execute(select(func.count()).select_from(t3.Revaluation)).scalar())],
                tables=[dict(key="policies", rows=_pol_rows(s, None, {}))])


register(Module("ifrs", "IFRS Accounting Engine", "محرك المحاسبة وفق المعايير الدولية",
                resources=[Resource("policies", "Accounting policies (versioned)", "السياسات المحاسبية", [F("standard", en="Standard (e.g. IAS 16)", ar="المعيار"), F("key", en="Key", ar="المفتاح"), F("value", en="Value", ar="القيمة"), F("effective_from", "date", "Effective from", "ساري من"), F("rationale", "textarea", "Rationale", "المبرر")],
                                     _pol_rows, _pol_create, [Action("review", "Review (different person)", "مراجعة", "approve", _pol_review)]),
                           Resource("revaluations", "IAS 16 revaluations", "إعادة التقييم", [N("asset_id", "Fixed asset ID", "رقم الأصل", min=1), F("as_of", "date", "Date", "التاريخ"), N("fair_value", "Fair value", "القيمة العادلة", min=0)], _reval_rows, _reval_create)],
                calcs=[Calc("standard_report", "Run a standard on ledger data (read-only)", "تشغيل معيار", [F("standard", "select", "Standard", "المعيار", options=sorted(STD)), F("as_of", "date", "As of", "")], _std_report),
                       Calc("standard_journal", "Post a standard's journals", "ترحيل قيود المعيار", [F("standard", "select", "Standard", "المعيار", options=sorted(STD_J)), F("as_of", "date", "As of", "")], _std_journal, level="approve"),
                       Calc("ecl_matrix", "IFRS 9 ECL provision matrix", "مصفوفة الخسائر الائتمانية", [F("exposures_json", "textarea", "Exposures JSON {bucket: amount}", ""), F("rates_json", "textarea", "Loss rates JSON {bucket: rate}", ""), N("forward_adj", "Forward-looking adjustment", "", required=False)],
                            lambda s, d: jsonable(_e(ifrs3.ecl_matrix, _j(d["exposures_json"], {}), _j(d["rates_json"], {}), float(d.get("forward_adj") or 0)))),
                       Calc("ecl_pd_lgd", "IFRS 9 PD x LGD x EAD", "احتمال التعثر × الخسارة × التعرض", [F("instruments_json", "textarea", "Instruments JSON [{id,ead,pd12,pd_lifetime,lgd,stage}]", ""), F("scenarios_json", "textarea", "Scenarios JSON (optional)", "", required=False)],
                            lambda s, d: jsonable(_e(ifrs3.ecl_pd_lgd_ead, _j(d["instruments_json"], []), _j(d.get("scenarios_json"))))),
                       Calc("stage", "IFRS 9 stage", "المرحلة", [N("days_past_due", "Days past due", "", min=0), F("sicr", "bool", "Significant increase in credit risk", "", required=False), F("impaired", "bool", "Credit impaired", "", required=False)],
                            lambda s, d: dict(stage=ifrs3.stage_transfer(int(d["days_past_due"]), bool(d.get("sicr")), bool(d.get("impaired"))))),
                       Calc("nrv", "IAS 2 NRV write-down", "صافي القيمة القابلة للتحقق", [N("cost", "Cost", "", min=0), N("estimated_selling_price", "Selling price", "", min=0), N("costs_to_complete_and_sell", "Costs to complete and sell", "", min=0), N("existing_writedown", "Existing write-down", "", required=False, min=0)],
                            _w(ifrs3.nrv_writedown, "cost", "estimated_selling_price", "costs_to_complete_and_sell", existing_writedown="existing_writedown")),
                       Calc("revaluation", "IAS 16 revaluation arithmetic", "إعادة التقييم", [N("carrying", "Carrying amount", "", min=0), N("fair_value", "Fair value", "", min=0), N("existing_surplus", "Existing surplus", "", required=False, min=0), N("prior_pl_loss", "Prior P&L loss", "", required=False, min=0)],
                            _w(ifrs3.revalue, "carrying", "fair_value", existing_surplus="existing_surplus", prior_pl_loss="prior_pl_loss")),
                       Calc("fx_translate", "IAS 21 monetary item translation", "ترجمة العملات", [N("fc_amount", "FC amount", ""), N("rate_transaction", "Rate at transaction", "", min=0), N("rate_closing", "Closing rate", "", min=0)], _w(ifrs3.translate_monetary, "fc_amount", "rate_transaction", "rate_closing")),
                       Calc("event_after_period", "IAS 10 event classification", "الأحداث اللاحقة", [F("event_date", "date", "Event date", ""), F("reporting_date", "date", "Reporting date", ""), F("authorised_date", "date", "Authorisation date", ""), F("evidence", "bool", "Evidence of condition at period end", "", required=False)],
                            lambda s, d: dict(classification=ifrs3.classify_event_after_period(d["event_date"], d["reporting_date"], d["authorised_date"], bool(d.get("evidence"))))),
                       Calc("cash_flow_indirect", "IAS 7 indirect cash flow", "التدفق النقدي غير المباشر", [N("profit_before_tax", "PBT", "الربح قبل الضريبة"), N("depreciation", "Depreciation", "الإهلاك"), N("finance_cost", "Finance cost", "تكلفة التمويل"), N("delta_receivables", "Increase in receivables", "الزيادة في المدينين"), N("delta_inventory", "Increase in inventory", "الزيادة في المخزون"), N("delta_payables", "Increase in payables", "الزيادة في الدائنين")] + [N(k, e, a, required=False, default=0) for k, e, a in (("tax_paid", "Tax paid", "ضريبة مدفوعة"), ("interest_paid", "Interest paid", "فوائد مدفوعة"), ("capex", "Capex", "إنفاق رأسمالي"), ("disposal_proceeds", "Disposal proceeds", "متحصلات بيع"), ("borrowings_raised", "Borrowings raised", "قروض مستلمة"), ("borrowings_repaid", "Borrowings repaid", "قروض مسددة"), ("dividends_paid", "Dividends paid", "توزيعات"), ("opening_cash", "Opening cash", "نقد أول"), ("closing_cash", "Closing cash", "نقد آخر"))],
                            lambda s, d: jsonable(_e(ifrs3.cash_flow_indirect, *[d[k] for k in ("profit_before_tax", "depreciation", "finance_cost", "delta_receivables", "delta_inventory", "delta_payables")], **{k: d.get(k) or 0 for k in ("tax_paid", "capex", "disposal_proceeds", "borrowings_raised", "borrowings_repaid", "dividends_paid", "interest_paid", "opening_cash", "closing_cash")})))],
                dashboard=_ifrs_dash))


# ============================================================================ H. VALUATION
def _run_rows(s, q, f):
    return [dict(row(r, ["id", "name", "method", "created_by", "created_at"]), result=json.loads(r.result_json)) for r in s.execute(select(t4.ValuationRun).order_by(t4.ValuationRun.id.desc())).scalars()]


def _dcf_calc(s, d):
    cfs = _j(d["cash_flows_json"], [])
    if not cfs:
        raise ValidationError("cash flows are required")
    r = _e(va.dcf, cfs, float(d["discount_rate"]), float(d["terminal_growth"]) if d.get("terminal_growth") not in (None, "") else None, mid_year=bool(d.get("mid_year")))
    eq = _e(va.ev_to_equity, r["value"], float(d.get("debt") or 0), float(d.get("cash") or 0))
    out = dict(dcf=r, equity_bridge=eq, labels=dict(assumptions="USER INPUTS: cash flows, discount rate and growth are assumptions supplied by the analyst, not facts."))
    return jsonable(out)


def _run_create(s, u, d):
    res = _dcf_calc(s, d)
    r = t4.ValuationRun(name=d["name"], method="DCF", inputs_json=json.dumps(jsonable(d), default=str), result_json=json.dumps(res), created_by=u)
    s.add(r)
    s.flush()
    return dict(id=r.id, **res)


def _val_dash(s):
    return dict(cards=[dict(key="saved_valuations", value=s.execute(select(func.count()).select_from(t4.ValuationRun)).scalar())], tables=[dict(key="runs", rows=_run_rows(s, None, {}))])


register(Module("valuation", "Business Valuation", "تقييم الأعمال",
                resources=[Resource("runs", "Saved DCF valuations", "تقييمات محفوظة", [F("name", en="Name", ar="الاسم"), F("cash_flows_json", "textarea", "Free cash flows JSON list", "التدفقات"), N("discount_rate", "Discount rate (WACC)", "معدل الخصم", min=0.0001),
                                     N("terminal_growth", "Terminal growth", "نمو نهائي", required=False), N("debt", "Debt", "الدين", required=False, min=0), N("cash", "Cash", "النقد", required=False, min=0), F("mid_year", "bool", "Mid-year", "", required=False)], _run_rows, _run_create)],
                calcs=[Calc("capm", "CAPM cost of equity", "تكلفة حقوق الملكية", [N("rf", "Risk-free", ""), N("beta", "Beta", ""), N("erp", "Equity risk premium", ""), N("size_premium", "Size premium", "", required=False), N("country_premium", "Country premium", "", required=False)], _w(va.capm, "rf", "beta", "erp", size_premium="size_premium", country_premium="country_premium")),
                       Calc("wacc", "WACC", "المتوسط المرجح لتكلفة رأس المال", [N("equity_value", "Equity value", "", min=0), N("debt_value", "Debt value", "", min=0), N("cost_equity", "Cost of equity", ""), N("pre_tax_cost_debt", "Pre-tax cost of debt", ""), N("tax_rate", "Tax rate", "")], _w(va.wacc, "equity_value", "debt_value", "cost_equity", "pre_tax_cost_debt", "tax_rate")),
                       Calc("dcf", "DCF", "التدفقات المخصومة", [F("cash_flows_json", "textarea", "Cash flows JSON list", ""), N("discount_rate", "Discount rate", "", min=0.0001), N("terminal_growth", "Terminal growth", "", required=False), N("debt", "Debt", "", required=False, min=0), N("cash", "Cash", "", required=False, min=0)], _dcf_calc),
                       Calc("sensitivity", "WACC x growth sensitivity", "حساسية", [F("cash_flows_json", "textarea", "Cash flows JSON", ""), F("waccs_json", "textarea", "WACC list JSON", ""), F("growths_json", "textarea", "Growth list JSON", ""), N("net_debt", "Net debt", "", required=False)],
                            lambda s, d: jsonable(_e(va.sensitivity_wacc_growth, _j(d["cash_flows_json"], []), _j(d["waccs_json"], []), _j(d["growths_json"], []), float(d.get("net_debt") or 0)))),
                       Calc("comparables", "Trading comparables", "المقارنات", [F("target_json", "textarea", "Target metrics JSON", ""), F("peers_json", "textarea", "Peers JSON [{name, ev_ebitda, ev_revenue, pe}]", "")], lambda s, d: jsonable(_e(va.comparables, _j(d["target_json"], {}), _j(d["peers_json"], []))))],
                dashboard=_val_dash))


# ============================================================================ I. ADVISORY
def _adv_rows(s, q, f):
    return [dict(key=k, title_en=v[0], title_ar=v[1]) for k, v in advisory.REPORTS.items()]


def _adv_build(s, d):
    r = _e(advisory.build, s, d["key"], int(d["year"]))
    return jsonable(r)


register(Module("advisory", "Financial Advisory Reporting", "تقارير الاستشارات المالية",
                resources=[Resource("reports", "Advisory report catalogue", "كتالوج التقارير", [], _adv_rows)],
                calcs=[Calc("build", "Build report preview", "معاينة التقرير", [F("key", "select", "Report", "التقرير", options=list(advisory.REPORTS)), N("year", "Year", "", min=2000)], _adv_build)],
                dashboard=lambda s: dict(cards=[dict(key="report_types", value=len(advisory.REPORTS))], tables=[dict(key="reports", rows=_adv_rows(s, None, {}))]),
                exports=[("advisory_catalogue", "Advisory catalogue", "كتالوج", lambda s: (["key", "title_en", "title_ar"], [[r["key"], r["title_en"], r["title_ar"]] for r in _adv_rows(s, None, {})]))]))


# ============================================================================ J. GROUP
def _ent_rows(s, q, f):
    return [dict(code=e.code, name=getattr(e, "name_en", None) or getattr(e, "name", None), functional_ccy=e.functional_ccy) for e in g2.entities(s)]


def _consolidate(s, d):
    r = g2.consolidate(s, d["upto"])
    keys = [k for k in r if k in ("checks", "income_statement", "balance_sheet", "eliminations", "ic_reconciliation", "consolidated_tb")]
    return jsonable({k: r[k] for k in keys} or {"keys": list(r)})


def _ic(s, d):
    return jsonable(g2.ic_reconciliation(s, d["upto"]))


register(Module("group", "Group Consolidation", "التجميع للمجموعة",
                resources=[Resource("entities", "Group entities", "كيانات المجموعة", [], _ent_rows)],
                calcs=[Calc("consolidate", "Consolidated statements and checks", "القوائم الموحدة", [F("upto", "date", "As of", "")], _consolidate),
                       Calc("intercompany", "Intercompany reconciliation", "مطابقة الشركات الشقيقة", [F("upto", "date", "As of", "")], _ic)],
                dashboard=lambda s: dict(cards=[dict(key="entities", value=len(g2.entities(s)))], tables=[dict(key="entities", rows=_ent_rows(s, None, {}))])))


# ============================================================================ K. TREASURY
def _fac_rows(s, q, f):
    return [row(x, ["id", "bank", "kind", "limit", "drawn", "rate_pct", "maturity"]) for x in s.execute(select(p2m.BankFacility)).scalars()]


def _fac_create(s, u, d):
    if D(d["drawn"] or 0) > D(d["limit"]):
        raise ValidationError("drawn amount cannot exceed the limit")
    x = p2m.BankFacility(bank=d["bank"], kind=d["kind"], limit=q2(d["limit"]), drawn=q2(d["drawn"] or 0), rate_pct=float(d["rate_pct"]), maturity=d["maturity"])
    s.add(x)
    s.flush()
    return row(x, ["id"])


def _tre_dash(s):
    as_of = date(2025, 12, 31)
    return jsonable(dict(cards=[dict(key="facilities", value=len(_fac_rows(s, None, {}))), dict(key="alerts", value=len(tr2.alerts(s, as_of)))],
                         tables=[dict(key="facilities", rows=_fac_rows(s, None, {})), dict(key="alerts", rows=[dict(alert=str(a)) for a in tr2.alerts(s, as_of)])]))


register(Module("treasury", "Treasury Management", "إدارة الخزينة",
                resources=[Resource("facilities", "Bank facilities", "التسهيلات البنكية", [F("bank", en="Bank", ar="البنك"), F("kind", "select", "Kind", "النوع", options=["TERM_LOAN", "REVOLVER", "LG", "LC", "OVERDRAFT"]), N("limit", "Limit", "الحد", min=0.01), N("drawn", "Drawn", "المسحوب", min=0), N("rate_pct", "Rate %", "النسبة", min=0), F("maturity", "date", "Maturity", "الاستحقاق")], _fac_rows, _fac_create)],
                calcs=[Calc("liquidity", "Daily liquidity", "السيولة اليومية", [F("start", "date", "From", ""), F("end", "date", "To", "")], lambda s, d: dict(rows=jsonable(tr2.daily_liquidity(s, d["start"], d["end"])))),
                       Calc("covenants", "Covenant compliance", "الالتزام بالتعهدات", [N("year", "Year", "", min=2000)], lambda s, d: jsonable(tr2.covenants(s, int(d["year"])))),
                       Calc("stress", "Liquidity stress test", "اختبار الضغط", [N("delay_weeks", "Collection delay (weeks)", "", min=0), N("collections_haircut", "Collections haircut", "", min=0), N("payments_increase", "Payments increase", "", min=0)],
                            lambda s, d: jsonable(tr2.stress_test(s, int(d["delay_weeks"]), float(d["collections_haircut"]), float(d["payments_increase"])))),
                       Calc("debt_maturity", "Debt maturity profile", "استحقاقات الدين", [F("as_of", "date", "As of", "")], lambda s, d: jsonable(tr2.debt_maturity(s, d["as_of"])))],
                dashboard=_tre_dash))


# ============================================================================ L. DATA WAREHOUSE
def _etl_rows(s, q, f):
    return [row(r, ["id", "status", "started_at", "finished_at", "rows_loaded"]) if hasattr(r, "rows_loaded") else row(r, ["id", "status"]) for r in s.execute(select(t3.EtlRun).order_by(t3.EtlRun.id.desc()).limit(50)).scalars()]


def _dw_refresh(s, d):
    return jsonable(dw.run_etl(s))


register(Module("dw", "Data Warehouse & Analytics", "مستودع البيانات والتحليلات",
                resources=[Resource("etl_runs", "ETL runs", "عمليات التحميل", [], _etl_rows)],
                calcs=[Calc("refresh", "Refresh warehouse", "تحديث المستودع", [], _dw_refresh, level="edit"),
                       Calc("validate", "Warehouse vs ledger checks", "مطابقة المستودع", [], lambda s, d: dict(checks=dw.validate(s))),
                       Calc("dataset_preview", "Dataset preview (BI view)", "معاينة", [F("view", "select", "View", "العرض", options=list(dw.VIEWS))],
                            lambda s, d: dict(csv=dw.export_dataset(s, d["view"]).decode("utf-8-sig").splitlines()[:25]))],
                dashboard=lambda s: dict(cards=[dict(key="etl_runs", value=s.execute(select(func.count()).select_from(t3.EtlRun)).scalar()), dict(key="views", value=len(dw.VIEWS))], tables=[dict(key="runs", rows=_etl_rows(s, None, {}))]),
                exports=[(v, v, v, (lambda vv: (lambda s: _view_rows(s, vv)))(v)) for v in dw.VIEWS]))


def _view_rows(s, view):
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError
    try:
        res = s.execute(text("SELECT * FROM %s" % view))
    except OperationalError:
        raise ValidationError("Warehouse view %s is not built yet; run the Refresh warehouse calculator first" % view)
    return list(res.keys()), [list(r) for r in res.fetchmany(5000)]
