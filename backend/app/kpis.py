"""KPI pack: every KPI carries its value, formula, prior-year comparative,
variance, a trend indicator and a plain-language explanation.

All FY2025 values are computed from POSTED journal lines.  FY2024 comparatives
come from the prior_year_figures table (demonstration inputs, labelled as such).
"""
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .ledger import D, balance, ZERO


def _pl(session, prefix, year):
    return balance(session, prefix, upto=date(year, 12, 31), side="c", since=date(year, 1, 1))


def _bs(session, prefix, year, side="d"):
    return balance(session, prefix, upto=date(year, 12, 31), side=side)


def prior_year(session: Session, year: int):
    return {k: D(v) for k, v in
            session.execute(select(m.PriorYearFigure.key, m.PriorYearFigure.value)
                            .where(m.PriorYearFigure.year == year - 1))}


def compute_kpis(session: Session, year: int = 2025):
    y = year
    # _pl returns credit-positive balances, so cost prefixes come back negative
    rev = _pl(session, "41", y)
    dcost = _pl(session, "51", y)
    opex = _pl(session, "61", y)
    dep = _pl(session, "69", y)
    fin = _pl(session, "81", y)
    zak = _pl(session, "91", y)
    gross = rev + dcost
    ebitda = gross + opex
    ebit = ebitda + dep
    pbz = ebit + fin
    net = pbz + zak

    cash = sum(_bs(session, c, y) for c in ("1101", "1102", "1103", "1104"))
    ar = _bs(session, "1201", y)
    inv = _bs(session, "13", y)
    prepaid = _bs(session, "140", y) - _bs(session, "1404", y)  # VAT input netted against VAT output
    ca = cash + ar + inv + prepaid
    ppe = _bs(session, "150", y) - _bs(session, "155", y, "c")
    ta = ca + ppe
    ap = _bs(session, "2101", y, "c")
    cl = sum(_bs(session, p, y, "c") for p in ("21", "23")) + (_bs(session, "2201", y, "c") - _bs(session, "1404", y))
    loans = _bs(session, "24", y, "c")
    tl = cl + loans
    eq = _bs(session, "3", y, "c") + net
    nwc = ca - cl

    py = prior_year(session, y)
    py_rev = py.get("revenue")
    py_net = py.get("net_profit")
    py_ebitda = py.get("ebitda")

    def pct(a, b):
        return (a / b * 100) if b else None

    def dso():
        return (ar / rev * 365) if rev else None

    def dpo():
        return (ap / (-dcost) * 365) if dcost else None  # dcost is negative -> positive days

    def dio():
        return (inv / (-dcost) * 365) if dcost else None

    def rnd(v, n=2):
        return round(v, n) if v is not None else None

    def indicator(value, prev, higher_is_better=True):
        if prev is None or value is None:
            return "stable"
        if value > prev:
            return "up" if higher_is_better else "down"
        if value < prev:
            return "down" if higher_is_better else "up"
        return "stable"

    K = []

    def add(key, en, ar_, value, formula, unit, prev=None, higher=True, expl="", expl_ar=""):
        var = (value - prev) if (prev is not None and value is not None) else None
        var_pct = (var / abs(prev) * 100) if (var is not None and prev) else None
        K.append(dict(key=key, name_en=en, name_ar=ar_, value=rnd(value), unit=unit, formula=formula,
                      previous=rnd(prev) if prev is not None else None,
                      variance=rnd(var) if var is not None else None,
                      variance_pct=rnd(var_pct, 1) if var_pct is not None else None,
                      indicator=indicator(value, prev, higher), explanation=expl, explanation_ar=expl_ar,
                      previous_note="FY2024 demonstration input" if prev is not None else None))

    add("revenue", "Revenue", "الإيرادات", rev, "Sum of revenue accounts (41xx)", "SAR", py_rev, True,
        "Total FY2025 billed revenue across the five streams.",
        "إجمالي الإيرادات المفوترة للسنة المالية 2025 عبر الأنشطة الخمسة.")
    add("gross_margin", "Gross Margin", "هامش الربح الإجمالي", pct(gross, rev),
        "(Revenue - direct costs) / revenue", "%", pct(py_rev - py.get("direct_costs", ZERO), py_rev) if py_rev else None,
        True, "Share of revenue left after direct project costs.",
        "نسبة الإيرادات المتبقية بعد التكاليف المباشرة للمشاريع.")
    add("ebitda", "EBITDA", "الأرباح قبل الفوائد والضرائب والإهلاك", ebitda,
        "Gross profit - operating expenses (excl. depreciation)", "SAR", py_ebitda, True,
        "Operating profitability before depreciation, finance and zakat.",
        "الربحية التشغيلية قبل الإهلاك والتمويل والزكاة.")
    add("net_profit", "Net Profit", "صافي الربح", net, "EBIT - finance costs - zakat", "SAR", py_net, True,
        "Bottom-line result for FY2025.", "النتيجة النهائية للسنة المالية 2025.")
    add("net_margin", "Net Margin", "هامش صافي الربح", pct(net, rev), "Net profit / revenue", "%",
        pct(py_net, py_rev) if py_rev and py_net else None, True,
        "Net profit per 100 SAR of revenue.", "صافي الربح لكل 100 ريال من الإيرادات.")
    add("current_ratio", "Current Ratio", "نسبة التداول", ca / cl if cl else None,
        "Current assets / current liabilities", "x", py.get("current_ratio"), True,
        "Short-term solvency: current assets per riyal of current liabilities.",
        "الملاءة قصيرة الأجل: الأصول المتداولة لكل ريال من الالتزامات المتداولة.")
    add("quick_ratio", "Quick Ratio", "نسبة السيولة السريعة", (ca - inv - prepaid) / cl if cl else None,
        "(Current assets - inventory - prepaids) / current liabilities", "x", None, True,
        "Liquidity excluding inventory and prepaid balances.",
        "السيولة بعد استبعاد المخزون والمصروفات المدفوعة مقدماً.")
    add("nwc", "Net Working Capital", "صافي رأس المال العامل", nwc,
        "Current assets - current liabilities", "SAR", None, True,
        "Operating liquidity cushion.", "هامش السيولة التشغيلية.")
    add("cash", "Cash and Bank", "النقد وأرصدة البنوك", cash, "Sum of cash GL accounts (110x)", "SAR", None, True,
        "Closing cash across petty cash and both bank accounts.",
        "النقد الختامي في العهد والحسابات البنكية.")
    add("dso", "Days Sales Outstanding", "فترة تحصيل العملاء (يوم)", dso(),
        "Trade receivables / revenue x 365", "days", py.get("dso_days"), False,
        "Average collection period from customers.", "متوسط فترة التحصيل من العملاء.")
    add("dpo", "Days Payable Outstanding", "فترة سداد الموردين (يوم)", dpo(),
        "Trade payables / direct costs x 365", "days", None, False,
        "Average payment period to suppliers.", "متوسط فترة السداد للموردين.")
    add("dio", "Days Inventory Outstanding", "فترة دوران المخزون (يوم)", dio(),
        "Inventory / direct costs x 365", "days", None, False,
        "Average days materials stay in inventory.", "متوسط بقاء المواد في المخزون.")
    add("ccc", "Cash Conversion Cycle", "دورة التحويل النقدي", (dso() or ZERO) + (dio() or ZERO) - (dpo() or ZERO),
        "DSO + DIO - DPO", "days", None, False,
        "Days between paying suppliers and collecting from customers.",
        "الأيام بين سداد الموردين والتحصيل من العملاء.")
    add("debt_equity", "Debt / Equity", "القروض إلى حقوق الملكية", loans / eq if eq else None,
        "Loans / equity (incl. current-year result)", "x", None, False,
        "Gearing: borrowed funds per riyal of equity.",
        "المديونية: الأموال المقترضة لكل ريال من حقوق الملكية.")
    add("roe", "Return on Equity", "العائد على حقوق الملكية", pct(net, eq),
        "Net profit / equity", "%", None, True,
        "Profit generated per 100 SAR of equity.", "الربح المحقق لكل 100 ريال من حقوق الملكية.")
    add("roa", "Return on Assets", "العائد على الأصول", pct(net, ta),
        "Net profit / total assets", "%", None, True,
        "Profit generated per 100 SAR of assets.", "الربح المحقق لكل 100 ريال من الأصول.")
    add("interest_cover", "Interest Cover", "تغطية الفوائد", ebit / (-fin) if fin else None,
        "EBIT / finance costs", "x", None, True,
        "How many times operating profit covers finance costs.",
        "عدد مرات تغطية الربح التشغيلي لتكاليف التمويل.")
    add("asset_turnover", "Asset Turnover", "دوران الأصول", rev / ta if ta else None,
        "Revenue / total assets", "x", None, True,
        "Revenue generated per riyal of assets.", "الإيرادات المتولدة لكل ريال من الأصول.")
    return K
