"""Unified reporting center: the 25 required reports, each mapped to a real generator. Exports PDF, Excel and Word,
Arabic and English. New generators here: working capital, manufacturing cost, catering cost, audit findings."""
import io
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from .. import reports as r1
from ..p2 import reports as r2
from ..p3 import kpi, models as t3
from . import models as t4
from .registry import jsonable

D = Decimal


def _std(key, en, ar, cols, rows, notes=None):
    return dict(key=key, group="Reporting Center", title_en=en, title_ar=ar,
                columns=[dict(key=c[0], en=c[1], ar=c[2], fmt=c[3] if len(c) > 3 else "text") for c in cols], rows=rows,
                notes=notes or [])


def r_working_capital(s, year=2025):
    f = kpi.figures(s, year)
    k = kpi.extended(f)
    rows = [[n, str(round(f[n], 2))] for n in ("receivables", "inventory", "payables", "current_assets", "current_liabilities", "cash")]
    for key in ("dso", "dio", "dpo", "ccc", "current_ratio", "quick_ratio"):
        if key in k:
            v = k[key]
            rows.append([key, str(v.get("value") if isinstance(v, dict) else v)])
    return _std("working-capital", "Working Capital Report", "تقرير رأس المال العامل", [("item", "Item", "البند"), ("value", "Value", "القيمة")], rows,
                ["FY%d from posted ledger entries; DSO/DIO/DPO on 365 days" % year])


def r_mfg(s, **_):
    rows = []
    for o in s.execute(select(t4.ProductionOrder)).scalars():
        rows.append([o.number, o.status, o.planned_qty, o.good_qty, o.material_actual, o.labor_hours, o.machine_hours, o.overhead_applied, o.total_cost, o.standard_cost])
    return _std("mfg-cost", "Manufacturing Cost Report", "تقرير تكلفة التصنيع",
                [("n", "Order", "الأمر"), ("st", "Status", "الحالة"), ("pq", "Planned", "المخطط", "number"), ("gq", "Good", "الجيد", "number"), ("mat", "Material", "المواد", "money"), ("lh", "Labor h", "ساعات", "number"),
                 ("mh", "Machine h", "ساعات آلة", "number"), ("oh", "Overhead", "غير مباشر", "money"), ("tc", "Total cost", "الإجمالي", "money"), ("sc", "Standard (material)", "المعياري", "money")], rows,
                ["Empty until production orders exist (Costing module)."] if not rows else [])


def r_catering(s, **_):
    from ..p3 import costing
    rows = []
    for r in s.execute(select(t3.Recipe)).scalars():
        c = costing.recipe_cost_db(s, r.code)
        rows.append([r.code, r.name, r.portions, c["effective_cost"], c["cost_per_portion"]])
    cost = costing.costs_by(s, "CATERING")
    rows += [["COST:" + k, "", "", v, ""] for k, v in cost.items()]
    return _std("catering-cost", "Catering Cost Report", "تقرير تكلفة الإعاشة",
                [("c", "Code", "الرمز"), ("n", "Name", "الاسم"), ("p", "Portions", "الحصص", "number"), ("e", "Effective cost", "التكلفة", "money"), ("pp", "Cost per portion", "تكلفة الحصة", "money")], rows)


def r_findings(s, **_):
    rows = [[f.engagement_id, f.title, f.classification, f.severity, f.amount, f.status, f.management_response or ""] for f in s.execute(select(t4.AuditFinding)).scalars()]
    return _std("audit-findings", "Audit Findings Report", "تقرير ملاحظات المراجعة",
                [("e", "Engagement", "المهمة"), ("t", "Finding", "الملاحظة"), ("c", "Class", "التصنيف"), ("s", "Severity", "الخطورة"), ("a", "Amount", "المبلغ", "money"), ("st", "Status", "الحالة"), ("r", "Management response", "رد الإدارة")], rows)


CATALOG = [
    ("trial-balance", "Trial Balance", "ميزان المراجعة", "p1"), ("general-ledger", "General Ledger", "دفتر الأستاذ", "p1"),
    ("income-statement", "Income Statement", "قائمة الدخل", "p1"), ("balance-sheet", "Balance Sheet", "قائمة المركز المالي", "p1"),
    ("cash-flow", "Cash Flow Statement", "قائمة التدفقات النقدية", "p1"), ("equity-changes", "Statement of Changes in Equity", "قائمة التغير في حقوق الملكية", "p1"),
    ("ar-aging", "Accounts Receivable Aging", "أعمار الذمم المدينة", "p1"), ("ap-aging", "Accounts Payable Aging", "أعمار الذمم الدائنة", "p1"),
    ("bank-reconciliation", "Bank Reconciliation", "التسوية البنكية", "p1"), ("inventory-valuation", "Inventory Valuation", "تقييم المخزون", "p1"),
    ("fixed-asset-register", "Fixed Asset Register", "سجل الأصول الثابتة", "p1"), ("depreciation-schedule", "Depreciation Schedule", "جدول الإهلاك", "p1"),
    ("vat-return", "VAT Report", "تقرير ضريبة القيمة المضافة", "p1"), ("zakat-working-paper", "Zakat Report", "تقرير الزكاة", "p1"),
    ("p2_wht", "WHT Report", "تقرير ضريبة الاستقطاع", "p2"), ("budget-vs-actual", "Budget vs Actual", "الموازنة مقابل الفعلي", "p1"),
    ("project-pl", "Project Profitability", "ربحية المشاريع", "p1"), ("mfg-cost", "Manufacturing Cost Report", "تقرير تكلفة التصنيع", "new"),
    ("catering-cost", "Catering Cost Report", "تقرير تكلفة الإعاشة", "new"), ("working-capital", "Working Capital Report", "تقرير رأس المال العامل", "new"),
    ("forecast-13-week", "Cash Flow Forecast", "توقع التدفق النقدي", "p1"), ("kpi-pack", "Financial KPI Report", "تقرير المؤشرات المالية", "p1"),
    ("p2_consolidated_bs", "Consolidated Financial Statements (balance sheet)", "القوائم الموحدة", "p2"), ("audit-findings", "Audit Findings Report", "تقرير ملاحظات المراجعة", "new"),
    ("p2_valuation", "Business Valuation Report", "تقرير تقييم الأعمال", "p2"),
]
NEW = {"mfg-cost": r_mfg, "catering-cost": r_catering, "working-capital": r_working_capital, "audit-findings": r_findings}


def build(s, key):
    if key in NEW:
        return NEW[key](s)
    if key.startswith("p2_"):
        return r2.run_report(s, key)
    return r1.run_report(s, key)


def to_docx(rep, lang):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    d = Document()
    ar = lang == "ar"
    h = d.add_heading(rep["title_ar"] if ar else rep["title_en"], 1)
    d.add_paragraph("Mohamed Mostafa Financial Consulting | ALFA Financial Intelligence ERP v2.2.0 | %s | SAR" % date.today().isoformat())
    d.add_paragraph("DEMO DATA - NOT REAL COMPANY FINANCIAL INFORMATION")
    cols = rep["columns"]
    tbl = d.add_table(rows=1, cols=len(cols))
    tbl.style = "Table Grid"
    for i, c in enumerate(cols):
        tbl.rows[0].cells[i].text = str(c["ar"] if ar else c["en"])
    for r in rep["rows"][:2000]:
        cells = tbl.add_row().cells
        for i, v in enumerate(r):
            cells[i].text = "" if v is None else str(v)
    if ar:
        for p in d.paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            pPr = p._p.get_or_add_pPr()
            bidi = OxmlElement("w:bidi")
            pPr.append(bidi)
    for n in rep.get("notes") or []:
        d.add_paragraph(str(n))
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def run_report_center(s, key, fmt="json", lang="ar"):
    from fastapi import Response
    from ..exports import to_excel, to_pdf
    if key not in [c[0] for c in CATALOG]:
        raise KeyError(key)
    rep = build(s, key)
    if fmt == "json":
        return jsonable(rep)
    if fmt == "xlsx":
        return Response(to_excel(rep), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": 'attachment; filename="%s.xlsx"' % key})
    if fmt == "pdf":
        return Response(to_pdf(rep, lang), media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="%s_%s.pdf"' % (key, lang)})
    if fmt == "docx":
        return Response(to_docx(rep, lang), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document", headers={"Content-Disposition": 'attachment; filename="%s_%s.docx"' % (key, lang)})
    raise KeyError(fmt)
