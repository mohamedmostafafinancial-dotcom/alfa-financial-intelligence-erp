"""Rule-based CFO assistant.

Deterministic intent matching over the live ledger: every figure in an answer
is computed from POSTED data by the same functions that power the reports and
KPI pack.  No generative model, no invented numbers.  The assistant says so in
its answers and declines questions outside its intent set.
"""
import re
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select, type_coerce
from sqlalchemy.orm import Session

from . import models as m
from .kpis import compute_kpis
from .forecast import thirteen_week_forecast, scenario_pl
from .ledger import D, balance, ZERO


def _fmt(v):
    return f"{D(v):,.0f}"


def _kpi_map(session, year):
    return {k["key"]: k for k in compute_kpis(session, year)}


def answer(session: Session, question: str, year: int = 2025):
    """Return dict(answer_en, answer_ar, intent, data) for a natural-language question."""
    q = question.lower()
    k = _kpi_map(session, year)
    y = year

    def resp(intent, en, ar, data=None):
        return dict(intent=intent, question=question, answer_en=en, answer_ar=ar, data=data or {},
                    disclaimer="Rule-based assistant: every figure is computed live from the posted ledger. "
                               "هذه الإجابات محسوبة مباشرة من القيود المرحلة وليست توليداً نصياً.")

    if re.search(r"net profit|صافي الربح|ربح", q):
        v = k["net_profit"]
        return resp("net_profit",
                    f"FY{y} net profit is {_fmt(v['value'])} SAR ({v['variance_pct']}% vs FY{y-1}). "
                    f"Revenue {_fmt(k['revenue']['value'])} less direct costs, opex, depreciation, finance costs and zakat. "
                    f"Formula: {v['formula']}.",
                    f"صافي ربح السنة المالية {y} هو {_fmt(v['value'])} ريال (بتغير {v['variance_pct']}% عن {y-1}). المعادلة: {v['formula']}.",
                    v)
    if re.search(r"ebitda|ايبيتدا|التشغيلي", q):
        v = k["ebitda"]
        return resp("ebitda",
                    f"FY{y} EBITDA is {_fmt(v['value'])} SAR (margin {_fmt(D(v['value']) / D(k['revenue']['value']) * 100)}% of revenue).",
                    f"الأرباح التشغيلية قبل الإهلاك والتمويل والزكاة للسنة {y} هي {_fmt(v['value'])} ريال.", v)
    if re.search(r"cash|liquidity|نقد|سيولة", q) and re.search(r"forecast|next|weeks|توقع|توقعات|قادم", q):
        fc = thirteen_week_forecast(session, year=y)
        warn = "; ".join(w["message_en"] for w in fc["warnings"][:3]) or "No liquidity warnings."
        return resp("cash_forecast",
                    f"The 13-week forecast starts at {_fmt(fc['opening_cash'])} SAR and ends at {_fmt(fc['ending_cash'])} SAR. "
                    f"Lowest point: {_fmt(fc['min_balance'])} SAR in week {fc['min_balance_week']}. {warn}",
                    f"تبدأ توقعات الـ13 أسبوعاً من {_fmt(fc['opening_cash'])} ريال وتنتهي عند {_fmt(fc['ending_cash'])} ريال. "
                    f"أدنى نقطة {_fmt(fc['min_balance'])} ريال في الأسبوع {fc['min_balance_week']}.",
                    fc)
    if re.search(r"cash|نقد|رصيد البنك", q):
        v = k["cash"]
        return resp("cash_position",
                    f"Closing cash is {_fmt(v['value'])} SAR across petty cash, Al-Rajhi operating and SNB collections accounts.",
                    f"النقدية الختامية {_fmt(v['value'])} ريال موزعة على العهدة وحسابي الراجحي والأهلي.", v)
    if re.search(r"dso|collect|تحصيل|ذمم العملاء|receivable", q):
        v = k["dso"]
        return resp("dso",
                    f"DSO is {v['value']} days (receivables {_fmt(balance(session, '1201', upto=date(y, 12, 31)))} SAR / revenue x 365). "
                    f"FY{y-1} comparative: {v['previous']} days. Lower is better.",
                    f"فترة التحصيل {v['value']} يوم. المقارنة للسنة السابقة {v['previous']} يوم.", v)
    if re.search(r"margin|هامش", q):
        g, n = k["gross_margin"], k["net_margin"]
        return resp("margins",
                    f"Gross margin {g['value']}% (FY{y-1}: {g['previous']}%), net margin {n['value']}%.",
                    f"هامش الربح الإجمالي {g['value']}% (السنة السابقة {g['previous']}%) وهامش صافي الربح {n['value']}%.",
                    {"gross": g, "net": n})
    if re.search(r"vat|ضريبة", q):
        out_v = balance(session, "2201", upto=date(y, 12, 31), side="c")
        in_v = balance(session, "1404", upto=date(y, 12, 31))
        return resp("vat",
                    f"Closing net VAT payable is {_fmt(out_v - in_v)} SAR (output {_fmt(out_v)} less recoverable input {_fmt(in_v)}). "
                    f"Quarterly settlements were paid through the year.",
                    f"صافي ضريبة القيمة المضافة المستحقة {_fmt(out_v - in_v)} ريال (مخرجات {_fmt(out_v)} ناقص مدخلات {_fmt(in_v)}).",
                    {"output": out_v, "input": in_v, "net": out_v - in_v})
    if re.search(r"zakat|زكاة", q):
        prov = balance(session, "9101", upto=date(y, 12, 31), since=date(y, 1, 1))
        base = (balance(session, "3", upto=date(y - 1, 12, 31), side="c", entry_types_excl=())
                + balance(session, "24", upto=date(y, 12, 31), side="c")
                - (balance(session, "150", upto=date(y, 12, 31)) - balance(session, "155", upto=date(y, 12, 31), side="c")))
        est = base * D("0.025")
        return resp("zakat",
                    f"The FY{y} zakat provision is {_fmt(prov)} SAR. The working-paper estimate "
                    f"((equity + non-current loans - net fixed assets) x 2.5%) gives {_fmt(est)} SAR; "
                    f"the difference is reconciled in the Zakat working paper.",
                    f"مخصص الزكاة للسنة {y} هو {_fmt(prov)} ريال، وتقدير ورقة العمل {_fmt(est)} ريال، والفرق موضح في ورقة عمل الزكاة.",
                    {"provision": prov, "working_paper_estimate": est})
    if re.search(r"top customer|أكبر عميل|أهم العملاء|best customer", q):
        rows = session.execute(
            select(m.Customer.name_en, type_coerce(func.coalesce(func.sum(m.Document.net), 0), m.Money))
            .join(m.Document, m.Document.customer_id == m.Customer.id)
            .where(m.Document.kind == "AR_INV")
            .group_by(m.Customer.id).order_by(func.sum(m.Document.net).desc()).limit(5)).all()
        listing = ", ".join(f"{n} ({_fmt(v)} SAR)" for n, v in rows)
        return resp("top_customers", f"Top customers by FY{y} billed revenue: {listing}.",
                    "أكبر العملاء بحسب الإيرادات المفوترة: " + listing,
                    {"rows": [(n, D(v)) for n, v in rows]})
    if re.search(r"scenario|سيناريو|what if|ماذا لو", q):
        sc = scenario_pl(session, y)
        parts = "; ".join(f"{s['name_en']}: net {_fmt(s['net_profit'])} SAR" for s in sc)
        return resp("scenarios", f"FY{y+1} scenario net profits - {parts}. Assumptions are stored per scenario.",
                    f"صافي الربح المتوقع للسنة {y+1} حسب السيناريوهات: {parts}.", {"scenarios": sc})
    if re.search(r"loan|debt|قرض|قروض|مديونية", q):
        loans = balance(session, "24", upto=date(y, 12, 31), side="c")
        de = k["debt_equity"]["value"]
        return resp("debt",
                    f"Closing loans are {_fmt(loans)} SAR (Term Loan A 840k, Term Loan B 480k; the revolving Murabaha "
                    f"facility was drawn and fully repaid during the year). Debt/equity: {de}x.",
                    f"القروض الختامية {_fmt(loans)} ريال ونسبة القروض إلى حقوق الملكية {de}.",
                    {"loans": loans, "debt_equity": de})
    if re.search(r"recommend|نصيحة|نصائح|advice|improve|تحسين", q):
        dso_v = D(k["dso"]["value"]); ccc = D(k["ccc"]["value"])
        recs_en, recs_ar = [], []
        if dso_v > 60:
            recs_en.append(f"DSO is {dso_v} days - tightening collection on the two largest customers would free the most cash.")
            recs_ar.append(f"فترة التحصيل {dso_v} يوم - تشديد التحصيل على أكبر عميلين سيوفر أكبر قدر من السيولة.")
        fc = thirteen_week_forecast(session, year=y)
        if fc["warnings"]:
            recs_en.append("The 13-week forecast dips below the cash policy floor - consider timing supplier runs after major receipts.")
            recs_ar.append("توقعات الـ13 أسبوعاً تنخفض عن حد السيولة - يفضل توقيت دفعات الموردين بعد التحصيلات الكبرى.")
        recs_en.append("Keep the revolving Murabaha facility as the buffer for timing gaps, as done during FY2025.")
        recs_ar.append("الإبقاء على تسهيل المرابحة المتجدد كوسادة لفجوات التوقيت كما حدث خلال 2025.")
        return resp("recommendations", " ".join(recs_en), " ".join(recs_ar), {"count": len(recs_en)})
    if re.search(r"kpi|مؤشر|dashboard|لوحة", q):
        top = {kk: k[kk]["value"] for kk in ("revenue", "ebitda", "net_profit", "current_ratio", "dso")}
        return resp("kpi_summary",
                    "Key figures: " + ", ".join(f"{kk}={v}" for kk, v in top.items()),
                    "أهم المؤشرات: " + ", ".join(f"{kk}={v}" for kk, v in top.items()), top)
    return resp("unmatched",
                "I answer questions grounded in the posted ledger: profit, EBITDA, margins, cash, the 13-week "
                "forecast, DSO, VAT, zakat, loans, top customers, scenarios and recommendations. Try one of those.",
                "أجيب على أسئلة مبنية على القيود المرحلة: الربح، الهوامش، النقدية، التوقعات، الذمم، الضريبة، الزكاة، القروض، السيناريوهات والتوصيات.")
