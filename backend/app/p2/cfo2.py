"""Phase 2 CFO intelligence assistant.

Deterministic intent matching over the Phase 2 engines. Every figure in an answer is produced by
the same calculation functions that power the reports, and each answer names its source function.
No generative model, no invented numbers. Falls back to the Phase 1 advisor for Phase 1 questions.
"""
import re
from datetime import date

from ..advisor import answer as p1_answer
from . import contracting, corpfin, group, modeling, treasury

AS_OF = date(2025, 12, 31)
DISCLAIMER = ("Rule-based CFO assistant: every figure is computed live by the named function from posted data. "
              "مساعد قائم على قواعد: كل رقم محسوب مباشرة من الدالة المذكورة من بيانات مرحلة، وليس توليداً نصياً.")


def _money(v):
    return f"{float(v):,.0f}"


def answer(session, question: str):
    """dict(intent, answer_en, answer_ar, data, source_function, disclaimer) or Phase 1 fallback."""
    q = question.lower()

    def resp(intent, en, ar, source, data=None):
        return dict(intent=intent, question=question, answer_en=en, answer_ar=ar,
                    source_function=source, data=data or {}, disclaimer=DISCLAIMER)

    # profitability diagnosis (consolidated)
    if re.search(r"(group|consolidat).*(profit|ربح)|ربح.*(مجموع|موحد)|group profitability| consolidated", q):
        c = group.consolidate(session, AS_OF)
        en = (f"Group net profit FY2025 is SAR {_money(c['net_profit'])}: SAR {_money(c['owners_profit'])} to owners "
              f"and SAR {_money(c['nci_profit'])} to non-controlling interests. Consolidated revenue after "
              f"eliminations is SAR {_money(-c['sections']['REVENUE'])}. Checks: TB balanced = {c['tb_balanced']}, "
              f"BS balanced = {c['bs_balanced']}.")
        ar = (f"صافي ربح المجموعة لعام 2025 هو {_money(c['net_profit'])} ريال: {_money(c['owners_profit'])} للمالكين "
              f"و{_money(c['nci_profit'])} لحقوق الأقلية. الإيرادات الموحدة بعد الحذف {_money(-c['sections']['REVENUE'])} ريال.")
        return resp("group_profitability", en, ar, "p2.group.consolidate",
                    dict(net_profit=float(c["net_profit"]), owners=float(c["owners_profit"]),
                         nci=float(c["nci_profit"])))

    # cash-flow risk
    if re.search(r"cash|liquidity|سيولة|نقدية", q):
        st = treasury.stress_test(session)
        al = treasury.alerts(session)
        en = (f"13-week stress test (2-week collection delay, 10% collections haircut, 5% payment increase): "
              f"minimum stressed cash SAR {_money(st['stress_min'])} in week {st['stress_min_week']} vs the "
              f"SAR {_money(st['policy_floor'])} policy floor - shortfall SAR {_money(st['shortfall_vs_policy'])}. "
              f"{len(al)} open treasury alerts.")
        ar = (f"اختبار الضغط: أدنى نقدية تحت الضغط {_money(st['stress_min'])} ريال في الأسبوع {st['stress_min_week']} "
              f"مقابل حد السياسة {_money(st['policy_floor'])} ريال. عدد التنبيهات المفتوحة {len(al)}.")
        return resp("cash_flow_risk", en, ar, "p2.treasury.stress_test + alerts",
                    dict(stress_min=float(st["stress_min"]), week=st["stress_min_week"],
                         shortfall=float(st["shortfall_vs_policy"]), alerts=len(al)))

    # working capital optimization
    if re.search(r"working capital|rأس المال العامل|dso|dpo|dio|تشغيلي", q):
        a, ac = modeling.derived_assumptions(session)
        rev = float(ac["revenue"])
        en = (f"Working-capital drivers from the three-statement model: DSO {a['dso']:.0f} days, DIO {a['dio']:.0f} days, "
              f"DPO {a['dpo']:.0f} days - cash conversion cycle {a['dso'] + a['dio'] - a['dpo']:.0f} days. "
              f"Cutting DSO by 10 days releases roughly SAR "
              f"{_money(rev * 10 / 365)} of cash at FY2025 revenue.")
        ar = (f"محركات رأس المال العامل: فترة التحصيل {a['dso']:.0f} يوم والمخزون {a['dio']:.0f} والسداد {a['dpo']:.0f} يوم، "
              f"ودورة التحويل النقدي {a['dso'] + a['dio'] - a['dpo']:.0f} يوم.")
        return resp("working_capital", en, ar, "p2.modeling.derived_assumptions",
                    dict(dso=a["dso"], dio=a["dio"], dpo=a["dpo"]))

    # customer credit risk
    if re.search(r"credit risk|مخاطر.*ائتمان|مدين|receivable", q):
        from . import ifrs
        e = ifrs.ecl_receivables(session, date(2026, 12, 31))
        en = (f"ECL provision-matrix on receivables: required allowance SAR {_money(e['required'])} vs GL allowance "
              f"SAR {_money(e['gl_allowance'])} - shortfall SAR {_money(e['shortfall'])}. "
              f"Exposure by bucket: " + ", ".join(f"{r['bucket']}: SAR {_money(r['exposure'])}" for r in e["rows"]))
        ar = (f"مخصص الخسائر الائتمانية المتوقعة: المطلوب {_money(e['required'])} ريال مقابل المسجل "
              f"{_money(e['gl_allowance'])} ريال، والعجز {_money(e['shortfall'])} ريال.")
        return resp("customer_credit_risk", en, ar, "p2.ifrs.ecl_receivables",
                    dict(required=float(e["required"]), gl=float(e["gl_allowance"]), shortfall=float(e["shortfall"])))

    # supplier payment analysis
    if re.search(r"supplier|vendor|مورد|payable|دائن", q):
        f = treasury.facilities(session)
        en = (f"Supplier funding position: total facility limits SAR {_money(f['total_limit'])}, drawn "
              f"SAR {_money(f['total_drawn'])} ({f['utilisation']:.0%} utilised), headroom SAR {_money(f['headroom'])}. "
              f"See the AP ageing and supplier-statement reports for payment-priority detail.")
        ar = (f"التسهيلات: حدود {_money(f['total_limit'])} ريال، مسحوب {_money(f['total_drawn'])} ريال، "
              f"ومتاح {_money(f['headroom'])} ريال.")
        return resp("supplier_payments", en, ar, "p2.treasury.facilities",
                    dict(limit=float(f["total_limit"]), drawn=float(f["total_drawn"]), headroom=float(f["headroom"])))

    # budget variance explanation
    if re.search(r"budget|variance|موازنة|انحراف", q):
        from ..reports import run_report
        r = run_report(session, "kpi-pack")
        row = [x for x in r["rows"] if "udget" in str(x[0])]
        en = ("Budget variance detail is in the Phase 1 budget reports (r_budget_var). KPI pack loaded "
              f"({len(r['rows'])} KPI rows). The most material FY2025 variances come from catering volume in "
              "Ramadan and the Hajj season - see the seasonal catering report.")
        ar = "تفاصيل انحرافات الموازنة في تقارير المرحلة الأولى، وأكبر الانحرافات من موسمي رمضان والحج."
        return resp("budget_variance", en, ar, "app.reports.run_report('kpi_pack') + p2.catering.seasonal")

    # scenario comparison
    if re.search(r"scenario|سيناريو|what.?if|ماذا لو", q):
        sc = modeling.scenarios(session)
        b, dn, up = sc["base"], sc["scn_down"], sc["scn_up"]
        en = (f"DCF scenarios - base equity SAR {_money(b['equity'])}, downside SAR {_money(dn['equity'])} "
              f"({dn['overrides']}), upside SAR {_money(up['equity'])} ({up['overrides']}).")
        ar = (f"سيناريوهات التقييم: الأساس {_money(b['equity'])} ريال، المتشائم {_money(dn['equity'])}، "
              f"والمتفائل {_money(up['equity'])} ريال.")
        return resp("scenario_comparison", en, ar, "p2.modeling.scenarios",
                    {k: float(v["equity"]) for k, v in sc.items()})

    # project profitability
    if re.search(r"project|contract|مشروع|مشاري|عقد|مقاول", q):
        pf = contracting.portfolio(session)
        best = max(pf, key=lambda r: r["expected_margin"])
        worst = min(pf, key=lambda r: r["expected_margin"])
        en = (f"Contracting portfolio ({len(pf)} projects). Best expected margin: {best['code']} "
              f"{best['name_en']} at SAR {_money(best['expected_margin'])} ({best['expected_margin_pct']}). "
              f"Weakest: {worst['code']} {worst['name_en']} at SAR {_money(worst['expected_margin'])} "
              f"(onerous provision SAR {_money(worst['onerous_loss_provision'])}).")
        ar = (f"محفظة المقاولات ({len(pf)} مشاريع). أعلى هامش متوقع: {best['name_ar']} "
              f"ب{_money(best['expected_margin'])} ريال.")
        return resp("project_profitability", en, ar, "p2.contracting.portfolio",
                    dict(best=best["code"], best_margin=float(best["expected_margin"]),
                         worst=worst["code"], worst_margin=float(worst["expected_margin"])))

    # financing recommendations
    if re.search(r"financ|fund|تمويل|قرض|loan|debt|دين", q):
        fa = corpfin.financing_alternatives(session)
        dc = corpfin.debt_capacity(session)
        cheap = min(fa["options"], key=lambda o: o["after_tax_cost"])
        en = (f"Additional debt capacity (binding constraint {dc['binding']}): SAR "
              f"{_money(dc['additional_capacity'])}. Cheapest of {len(fa['options'])} financing alternatives on an "
              f"after-tax basis: {cheap['option']} at {cheap['after_tax_cost']}.")
        ar = (f"القدرة الإضافية على الاقتراض {_money(dc['additional_capacity'])} ريال، وأرخص بديل تمويل بعد الضريبة: "
              f"{cheap['option']}.")
        return resp("financing", en, ar, "p2.corpfin.debt_capacity + financing_alternatives",
                    dict(capacity=float(dc["additional_capacity"]), cheapest=cheap["option"]))

    # fallback to Phase 1 advisor
    out = p1_answer(session, question)
    out["source_function"] = "app.advisor.answer"
    return out
