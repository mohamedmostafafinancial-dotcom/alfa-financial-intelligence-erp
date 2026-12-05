"""Module H: 12 advisory reports, each exportable to PDF, Excel and Word in Arabic and English.
Content is computed from the ledger (kpi.figures/extended) and valuation helpers. Narrative text is
rule-based and template-driven, not generative. Valuation inputs are labelled ASSUMPTION."""
import io

from . import kpi, valuation
from ..exports import to_excel, to_pdf

REPORTS = {
    "financial_performance": ("Financial Performance Review", "مراجعة الأداء المالي", ["revenue", "gross_profit", "ebitda", "ebit", "net_profit"]),
    "financial_position": ("Financial Position Analysis", "تحليل المركز المالي", ["total_assets", "current_assets", "current_liabilities", "debt", "equity"]),
    "cash_flow": ("Cash Flow Analysis", "تحليل التدفقات النقدية", ["cash", "net_profit", "depreciation"]),
    "working_capital": ("Working Capital Review", "مراجعة رأس المال العامل", ["receivables", "inventory", "payables", "current_assets", "current_liabilities"]),
    "cost_structure": ("Cost Structure Analysis", "تحليل هيكل التكاليف", ["revenue", "direct_costs", "opex", "depreciation", "finance_cost"]),
    "profitability": ("Profitability Analysis", "تحليل الربحية", ["revenue", "gross_profit", "ebitda", "net_profit"]),
    "budget_variance": ("Budget Variance Analysis", "تحليل انحرافات الموازنة", ["revenue", "direct_costs", "opex"]),
    "financial_risk": ("Financial Risk Assessment", "تقييم المخاطر المالية", ["debt", "equity", "cash", "current_liabilities"]),
    "business_valuation": ("Business Valuation", "تقييم الأعمال", ["ebitda", "debt", "cash"]),
    "restructuring": ("Financial Restructuring", "إعادة الهيكلة المالية", ["debt", "ebitda", "cash", "current_liabilities"]),
    "turnaround": ("Financial Turnaround", "خطة التحول المالي", ["net_profit", "ebitda", "cash", "current_liabilities"]),
    "investment_feasibility": ("Investment Feasibility", "جدوى الاستثمار", ["ebitda", "cash", "debt"]),
}
SECTIONS = [("Executive summary", "الملخص التنفيذي"), ("Key findings", "النتائج الرئيسية"), ("Financial tables", "الجداول المالية"),
            ("KPI dashboard", "لوحة المؤشرات"), ("Historical trends", "الاتجاهات التاريخية"), ("Risk assessment", "تقييم المخاطر"),
            ("Financial analysis", "التحليل المالي"), ("Recommendations", "التوصيات"), ("Supporting calculations", "الحسابات المساندة"),
            ("Management action plan", "خطة عمل الإدارة")]


def build(session, key, year=2025, assumptions=None):
    if key not in REPORTS:
        raise KeyError(key)
    en, ar, fig_keys = REPORTS[key]
    f = kpi.figures(session, year)
    k = kpi.extended(f)
    prev = None
    try:
        prev = kpi.figures(session, year - 1)
        if not prev["revenue"]:
            prev = None
    except Exception:  # noqa: BLE001
        prev = None
    health = kpi.health_score(k)
    alerts = kpi.alerts_and_recommendations(k)
    rows = []
    add = lambda sec, item, val: rows.append([sec, item, val])
    n_alerts = len(alerts)
    add(0, "Scope", "FY%d ledger, posted entries only" % year)
    add(0, "Health score", "%s (%s)" % (health["score"], health["band"]))
    for a in alerts[:3] or []:
        add(1, a["severity"], a["message"])
    if not alerts:
        add(1, "Alerts", "none triggered by the configured thresholds")
    for fk in fig_keys:
        add(2, fk, round(f[fk], 2))
    for kk in ("gross_margin_pct", "ebitda_margin_pct", "net_margin_pct", "current_ratio", "debt_to_equity", "ccc"):
        v = k[kk]["value"]
        add(3, kk, None if v is None else round(v, 2))
    if prev:
        add(4, "revenue prior year", round(prev["revenue"], 2))
    else:
        add(4, "prior year", "no prior-year ledger data: trend not available")
    add(5, "alerts raised", n_alerts)
    add(6, "net_debt", round(k["net_debt"]["value"], 2))
    for a in alerts:
        add(7, a["message"], a["recommendation"])
    for kk in ("gross_margin_pct", "current_ratio", "ccc"):
        add(8, kk, k[kk]["methodology"])
    if key in ("business_valuation", "investment_feasibility"):
        a = dict(growth=0.03, wacc=0.11, years=5)
        a.update(assumptions or {})
        cfs = [f["ebitda"] * (1 + a["growth"]) ** i * 0.6 for i in range(1, a["years"] + 1)]
        d = valuation.dcf(cfs, a["wacc"], terminal_growth=0.02)
        add(8, "ASSUMPTION growth/wacc/FCF-to-EBITDA 60%/terminal g 2%", "%s / %s" % (a["growth"], a["wacc"]))
        add(8, "DCF enterprise value (assumption-based)", round(d["value"], 2))
        add(8, "DCF equity value", round(d["value"] - k["net_debt"]["value"], 2))
    add(9, "Owner/deadline", "to be assigned by management (template item)")
    cols = [dict(key="s", en="Section", ar="القسم", fmt="text"), dict(key="i", en="Item", ar="البند", fmt="text"),
            dict(key="v", en="Value", ar="القيمة", fmt="text")]
    out = []
    for sec, item, val in rows:
        out.append(["%s | %s" % SECTIONS[sec], str(item), "" if val is None else str(val)])
    return dict(key=key, group="advisory", title_en=en, title_ar=ar, columns=cols, rows=out, meta=dict(year=year))


def export(session, key, fmt, lang="en", year=2025):
    r = build(session, key, year)
    if fmt == "pdf":
        return to_pdf(r, lang), "application/pdf"
    if fmt == "xlsx":
        return to_excel(r), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if fmt == "docx":
        return to_docx(r, lang), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    raise ValueError("format must be pdf, xlsx or docx")


def to_docx(r, lang="en"):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    ar = lang == "ar"
    d = Document()
    h = d.add_heading(r["title_ar"] if ar else r["title_en"], 1)
    t = d.add_table(rows=1, cols=3)
    t.style = "Light Grid Accent 1"
    for c, col in zip(t.rows[0].cells, r["columns"]):
        c.text = col["ar"] if ar else col["en"]
    for row in r["rows"]:
        cells = t.add_row().cells
        for c, v in zip(cells, row):
            c.text = v
    if ar:
        for p in d.paragraphs + [p for row in t.rows for c in row.cells for p in c.paragraphs]:
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            pPr = p._p.get_or_add_pPr()
            bidi = OxmlElement("w:bidi")
            pPr.append(bidi)
        tblPr = t._tbl.tblPr
        tblPr.append(OxmlElement("w:bidiVisual"))
    d.add_paragraph("ALFA Integrated Services Company (fictional demonstration data)")
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()
