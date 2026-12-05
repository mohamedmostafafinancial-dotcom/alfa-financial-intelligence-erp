"""Excel and PDF export for any report in the registry.

Excel: openpyxl workbook with a styled header, typed columns and totals row.
PDF: reportlab table with an embedded Arabic font; Arabic strings are reshaped
and bidi-reordered so they render correctly.  Every PDF carries the fictional
company header and a "demonstration data" footer.
"""
import io
from datetime import date
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

NAVY = "1F3864"
GOLD = "BF9000"

AR_FONT = "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf"
AR_FONT_BOLD = "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf"
import os
if not os.path.exists(AR_FONT):
    AR_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    AR_FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _is_money(col):
    return col.get("fmt") == "money"


def _fmt_value(v, fmt):
    if v is None:
        return ""
    if isinstance(v, Decimal):
        return float(v)
    return v


def to_excel(report: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = report["key"][:28]
    ws.sheet_view.rightToLeft = True
    head_fill = PatternFill("solid", fgColor=NAVY)
    ws.append([report["title_en"] + " | " + report["title_ar"]])
    ws["A1"].font = Font(bold=True, size=13, color=NAVY)
    ws.append(["ALFA Integrated Services Company (fictional demonstration data)"])
    ws["A2"].font = Font(size=9, italic=True, color="808080")
    ws.append([])
    header = [f'{c["en"]}\n{c["ar"]}' if c["ar"] and c["ar"] != c["en"] else c["en"] for c in report["columns"]]
    ws.append(header)
    hrow = ws.max_row
    for cell in ws[hrow]:
        cell.fill = head_fill
        cell.font = Font(bold=True, color="FFFFFF", size=9)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    money_cols = [i for i, c in enumerate(report["columns"]) if _is_money(c)]
    for row in report["rows"]:
        ws.append([_fmt_value(v, c["fmt"]) for v, c in zip(row, report["columns"])])
    for r in range(hrow + 1, ws.max_row + 1):
        for i in money_cols:
            cell = ws.cell(row=r, column=i + 1)
            cell.number_format = "#,##0.00"
    for i in range(len(report["columns"])):
        ws.column_dimensions[get_column_letter(i + 1)].width = 22
    meta = report.get("meta") or {}
    ws.append([])
    for k in ("total", "total_debit", "total_credit", "total_assets", "net_profit", "closing", "total_open"):
        if k in meta and isinstance(meta[k], Decimal):
            ws.append([k.replace("_", " ").title(), float(meta[k])])
            ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
            ws.cell(row=ws.max_row, column=2).number_format = "#,##0.00"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _shape(text):
    """Reshape Arabic for reportlab (which does no bidi/shaping itself)."""
    if not isinstance(text, str) or not any("؀" <= ch <= "ۿ" for ch in text):
        return text
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(text))
    except Exception:
        return text


def to_pdf(report: dict, lang: str = "ar") -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer

    pdfmetrics.registerFont(TTFont("ARF", AR_FONT))
    pdfmetrics.registerFont(TTFont("ARFB", AR_FONT_BOLD))
    pdfmetrics.registerFont(TTFont("DVF", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
    pdfmetrics.registerFont(TTFont("DVFB", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=14 * mm, bottomMargin=12 * mm)
    title_style = ParagraphStyle("t", fontName="ARFB", fontSize=14, textColor=colors.HexColor("#1F3864"),
                                 alignment=2 if lang == "ar" else 0)
    sub_style = ParagraphStyle("s", fontName="ARF", fontSize=8, textColor=colors.grey,
                               alignment=2 if lang == "ar" else 0)
    elements = [
        Paragraph(_shape(report["title_ar"]) + ' | <font name="DVFB">' + report["title_en"] + "</font>", title_style),
        Paragraph(_shape("شركة ألفا للخدمات المتكاملة - بيانات توضيحية وهمية")
                  + ' | <font name="DVF">ALFA Integrated Services Company - fictional demonstration data</font>',
                  sub_style),
        Paragraph(f'<font name="DVF">FY2025 | {date.today().isoformat()}</font>', sub_style),
        Spacer(1, 6),
    ]
    header = [_shape((c["ar"] if lang == "ar" and c["ar"] else c["en"]) or c["en"]) for c in report["columns"]]
    data = [header]
    for row in report["rows"]:
        line = []
        for v, c in zip(row, report["columns"]):
            if isinstance(v, Decimal):
                line.append(f"{v:,.2f}")
            elif v is None:
                line.append("")
            else:
                line.append(_shape(str(v)))
        data.append(line)
    truncated = False
    if len(data) > 302:  # keep PDFs manageable; Excel carries the full data
        data = data[:302]
        truncated = True
    ncols = max(1, len(header))
    width = doc.width
    col_w = [width / ncols] * ncols
    table = Table(data, colWidths=col_w, repeatRows=1)

    def _has_ar(t):
        return any("؀" <= ch <= "ۿ" for ch in t)

    style_cmds = [("FONTNAME", (0, 0), (-1, 0), "DVFB")]
    for r in range(len(data)):
        for c in range(ncols):
            cell = data[r][c]
            style_cmds.append(("FONTNAME", (c, r), (c, r),
                               ("ARFB" if r == 0 else "ARF") if _has_ar(cell) else ("DVFB" if r == 0 else "DVF")))
    table.setStyle(TableStyle(style_cmds + [
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3864")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F2F2F2")]),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#BFBFBF")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    elements.append(table)
    meta = report.get("meta") or {}
    notes = [str(meta[k]) for k in ("note", "notes") if k in meta]
    if truncated:
        notes.append("PDF truncated to 300 rows; the Excel export contains the full report.")
    if notes:
        elements += [Spacer(1, 6), Paragraph(_shape(" | ".join(notes)), sub_style)]
    doc.build(elements)
    return buf.getvalue()
