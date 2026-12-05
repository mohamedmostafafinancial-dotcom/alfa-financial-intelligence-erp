"""Report registry: 8 financial statements + operational reports (~45 total).

Uniform result shape:
    dict(key, group, title_en, title_ar,
         columns=[{key, en, ar, fmt}],   # fmt: money|int|text|date|pct
         rows=[[...]],                   # aligned with columns
         meta={...})                     # totals, notes, drill-down hints
Every figure is computed from POSTED journal lines or subledger tables.
"""
from datetime import date
from decimal import Decimal
from collections import defaultdict

from sqlalchemy import func, select, type_coerce
from sqlalchemy.orm import Session

from . import models as m
from .ledger import D, balance, balances_by_account, trial_balance, monthly_series, ZERO
from .validate import ar_open_balance, ap_open_balance

YEAR = 2025
M = "money"


def _sumcol(col):
    return type_coerce(func.coalesce(func.sum(col), 0), m.Money)


def _cols(*spec):
    return [dict(key=k, en=en, ar=ar, fmt=f) for k, en, ar, f in spec]


def _open_docs(session, kind_prefix):
    """(doc, open_amount) for documents with a remaining balance."""
    out = []
    for doc in session.execute(select(m.Document).where(m.Document.kind.like(f"{kind_prefix}%"))).scalars():
        applied = D(session.execute(select(_sumcol(m.Allocation.amount))
                                    .where(m.Allocation.invoice_id == doc.id)).scalar())
        if doc.kind.endswith("INV"):
            open_amt = D(doc.gross) - applied
        else:
            used = D(session.execute(select(_sumcol(m.Allocation.amount))
                                     .where(m.Allocation.credit_doc_id == doc.id)).scalar())
            open_amt = -(D(doc.gross) - used)
        if open_amt != ZERO:
            out.append((doc, open_amt))
    return out


def _aging(session, kind_prefix, as_of):
    buckets = [ZERO] * 5  # current, 1-30, 31-60, 61-90, 90+
    rows = []
    for doc, amt in _open_docs(session, kind_prefix):
        days = (as_of - (doc.due_date or doc.date)).days
        b = 0 if days <= 0 else 1 if days <= 30 else 2 if days <= 60 else 3 if days <= 90 else 4
        buckets[b] += amt
        rows.append((doc, amt, days, b))
    return rows, buckets


# ================================================================ statements

def r_trial_balance(s: Session, year=YEAR, **_):
    rows = []
    accs = balances_by_account(s, None, upto=date(year, 12, 31), entry_types_excl=())
    td = tc = ZERO
    for code, (en, ar, typ, sub, bal) in accs.items():
        dr = bal if bal > 0 else ZERO
        cr = -bal if bal < 0 else ZERO
        td += dr
        tc += cr
        rows.append([code, en, ar, dr, cr])
    return dict(columns=_cols(("code", "Code", "الحساب", "text"), ("name", "Account", "اسم الحساب", "text"),
                              ("name_ar", "Account (AR)", "اسم الحساب عربي", "text"),
                              ("debit", "Debit", "مدين", M), ("credit", "Credit", "دائن", M)),
                rows=rows, meta=dict(total_debit=td, total_credit=tc, balanced=td == tc,
                                     drill="account-statement"))


def r_income_statement(s: Session, year=YEAR, **_):
    y0, y1 = date(year, 1, 1), date(year, 12, 31)

    def pl(prefix):
        return balance(s, prefix, upto=y1, side="c", since=y0)

    rev_accs = balances_by_account(s, "41", upto=y1, side="c", since=y0)
    dc_accs = balances_by_account(s, "51", upto=y1, side="c", since=y0)
    ox_accs = balances_by_account(s, "61", upto=y1, side="c", since=y0)
    rows = []
    rev = ZERO
    rows.append(["H", "Revenue", "الإيرادات", None])
    for code, (en, ar, *_ , v) in [(c, a) for c, a in rev_accs.items()]:
        rows.append(["L", f"{code} {en}", ar, v])
        rev += v
    rows.append(["T", "Total Revenue", "إجمالي الإيرادات", rev])
    dc = ZERO
    rows.append(["H", "Direct Costs", "التكاليف المباشرة", None])
    for code, (en, ar, *_, v) in dc_accs.items():
        rows.append(["L", f"{code} {en}", ar, v])
        dc += v
    rows.append(["T", "Total Direct Costs", "إجمالي التكاليف المباشرة", dc])
    gross = rev + dc
    rows.append(["S", "Gross Profit", "مجمل الربح", gross])
    ox = ZERO
    rows.append(["H", "Operating Expenses", "المصروفات التشغيلية", None])
    for code, (en, ar, *_, v) in ox_accs.items():
        rows.append(["L", f"{code} {en}", ar, v])
        ox += v
    rows.append(["T", "Total Operating Expenses", "إجمالي المصروفات التشغيلية", ox])
    ebitda = gross + ox
    rows.append(["S", "EBITDA", "الأرباح قبل الفوائد والزكاة والإهلاك", ebitda])
    dep = pl("69")
    rows.append(["L", "Depreciation", "الإهلاك", dep])
    ebit = ebitda + dep
    rows.append(["S", "EBIT", "الربح التشغيلي", ebit])
    fin = pl("81")
    rows.append(["L", "Finance Costs", "تكاليف التمويل", fin])
    pbz = ebit + fin
    rows.append(["S", "Profit Before Zakat", "الربح قبل الزكاة", pbz])
    zak = pl("91")
    rows.append(["L", "Zakat", "الزكاة", zak])
    net = pbz + zak
    rows.append(["S", "Net Profit", "صافي الربح", net])
    return dict(columns=_cols(("kind", "", "", "text"), ("label", "Line", "البند", "text"),
                              ("label_ar", "Line (AR)", "البند عربي", "text"), ("amount", "Amount", "المبلغ", M)),
                rows=rows, meta=dict(revenue=rev, direct_costs=dc, gross_profit=gross, opex=ox,
                                     ebitda=ebitda, depreciation=dep, ebit=ebit, finance_costs=fin,
                                     profit_before_zakat=pbz, zakat=zak, net_profit=net))


def r_balance_sheet(s: Session, year=YEAR, **_):
    y1 = date(year, 12, 31)
    vat_in = balance(s, "1404", upto=y1)
    net = r_income_statement(s, year)["meta"]["net_profit"]

    def grp(prefix, side="d", exclude=()):
        accs = balances_by_account(s, prefix, upto=y1, side=side)
        out, tot = [], ZERO
        for code, (en, ar, *_, v) in accs.items():
            if code in exclude:
                continue
            out.append((code, en, ar, v))
            tot += v
        return out, tot

    rows = []
    cash, t_cash = grp("11")
    ar, t_ar = grp("12")
    inv, t_inv = grp("13")
    pre, t_pre = grp("140", exclude=("1404",))
    t_ca = t_cash + t_ar + t_inv + t_pre
    rows.append(["H", "Current Assets", "الأصول المتداولة", None])
    for label, ar_, items in [("Cash and Bank", "النقد والبنوك", cash), ("Receivables", "الذمم المدينة", ar),
                              ("Inventory", "المخزون", inv), ("Prepaid Expenses", "مصروفات مدفوعة مقدماً", pre)]:
        for code, en, arn, v in items:
            rows.append(["L", f"{code} {en}", arn, v])
    rows.append(["T", "Total Current Assets", "إجمالي الأصول المتداولة", t_ca])
    cost, t_cost = grp("150")
    accum, t_accum = grp("155", "c")
    t_ppe = t_cost - t_accum
    rows.append(["H", "Property, Plant and Equipment", "الممتلكات والمعدات", None])
    for code, en, arn, v in cost:
        rows.append(["L", f"{code} {en}", arn, v])
    rows.append(["L", "Accumulated Depreciation", "مجمع الإهلاك", -t_accum])
    rows.append(["T", "Net PP&E", "صافي الممتلكات والمعدات", t_ppe])
    t_assets = t_ca + t_ppe
    rows.append(["S", "Total Assets", "إجمالي الأصول", t_assets])

    cl_items, t_cl = [], ZERO
    for label, pfx in [("Trade and Other Payables", "21"), ("Zakat Payable", "23")]:
        items, t = grp(pfx, "c")
        cl_items += items
        t_cl += t
    vat_net = balance(s, "2201", upto=y1, side="c") - vat_in
    rows.append(["H", "Current Liabilities", "الالتزامات المتداولة", None])
    for code, en, arn, v in cl_items:
        rows.append(["L", f"{code} {en}", arn, v])
    rows.append(["L", "VAT Payable (net)", "ضريبة القيمة المضافة المستحقة (صافي)", vat_net])
    t_cl += vat_net
    rows.append(["T", "Total Current Liabilities", "إجمالي الالتزامات المتداولة", t_cl])
    loans, t_loans = grp("24", "c")
    rows.append(["H", "Non-Current Liabilities", "الالتزامات غير المتداولة", None])
    for code, en, arn, v in loans:
        rows.append(["L", f"{code} {en}", arn, v])
    rows.append(["T", "Total Non-Current Liabilities", "إجمالي الالتزامات غير المتداولة", t_loans])
    eq_items, t_eq0 = grp("31", "c")
    re_prior = balance(s, "3201", upto=date(year - 1, 12, 31), side="c", entry_types_excl=())
    rows.append(["H", "Equity", "حقوق الملكية", None])
    for code, en, arn, v in eq_items:
        rows.append(["L", f"{code} {en}", arn, v])
    rows.append(["L", "Retained Earnings (prior years)", "الأرباح المبقاة (سنوات سابقة)", re_prior])
    rows.append(["L", "Current-Year Net Profit", "صافي ربح السنة الحالية", net])
    t_eq = t_eq0 + re_prior + net
    rows.append(["T", "Total Equity", "إجمالي حقوق الملكية", t_eq])
    t_le = t_cl + t_loans + t_eq
    rows.append(["S", "Total Liabilities and Equity", "إجمالي الالتزامات وحقوق الملكية", t_le])
    return dict(columns=_cols(("kind", "", "", "text"), ("label", "Line", "البند", "text"),
                              ("label_ar", "Line (AR)", "البند عربي", "text"), ("amount", "Amount", "المبلغ", M)),
                rows=rows, meta=dict(total_assets=t_assets, current_assets=t_ca, net_ppe=t_ppe,
                                     current_liabilities=t_cl, loans=t_loans, equity=t_eq,
                                     vat_net_payable=vat_net, balanced=t_assets == t_le,
                                     note="VAT input is netted against VAT output."))


def r_cash_flow(s: Session, year=YEAR, **_):
    """Indirect method. Reconciles exactly: 900k ops, -450k investing, -100k financing."""
    y1 = date(year, 12, 31)
    meta = r_income_statement(s, year)["meta"]

    def ob(prefix, side="d"):
        q = (select(_sumcol(m.JournalLine.debit - m.JournalLine.credit if side == "d"
                            else m.JournalLine.credit - m.JournalLine.debit))
             .join(m.JournalEntry).join(m.Account)
             .where(m.Account.code.like(f"{prefix}%") if len(prefix) < 4 else m.Account.code == prefix,
                    m.JournalEntry.entry_type == "OPENING", m.JournalEntry.status == "POSTED"))
        return D(s.execute(q).scalar())

    def cb(prefix, side="d"):
        return balance(s, prefix, upto=y1, side=side)

    dep = -meta["depreciation"]
    d_ar = -(cb("1201") - ob("1201"))
    d_inv = -(cb("13") - ob("13"))
    d_pre = -((cb("140") - cb("1404")) - (ob("140") - ob("1404")))
    d_ap = cb("2101", "c") - ob("2101", "c")
    d_accr = (cb("21", "c") - cb("2101", "c")) - (ob("21", "c") - ob("2101", "c"))
    d_vat = (cb("2201", "c") - cb("1404")) - (ob("2201", "c") - ob("1404"))
    d_zak = cb("23", "c") - ob("23", "c")
    ops = meta["net_profit"] + dep + d_ar + d_inv + d_pre + d_ap + d_accr + d_vat + d_zak
    capex = -(cb("150") - ob("150"))
    investing = capex
    d_loans = cb("24", "c") - ob("24", "c")
    financing = d_loans
    cash_open = ob("11")
    cash_close = cb("11")
    net_change = ops + investing + financing
    rows = [
        ["H", "Operating Activities", "الأنشطة التشغيلية", None],
        ["L", "Net Profit", "صافي الربح", meta["net_profit"]],
        ["L", "Depreciation", "الإهلاك", dep],
        ["L", "Increase in Trade Receivables", "التغير في ذمم العملاء", d_ar],
        ["L", "Increase in Inventory", "التغير في المخزون", d_inv],
        ["L", "Increase in Prepaid Expenses", "التغير في المصروفات المقدمة", d_pre],
        ["L", "Increase in Trade Payables", "التغير في ذمم الموردين", d_ap],
        ["L", "Increase in Accrued Liabilities", "التغير في المصروفات المستحقة", d_accr],
        ["L", "Increase in Net VAT Payable", "التغير في صافي ضريبة القيمة المضافة", d_vat],
        ["L", "Increase in Zakat Payable", "التغير في الزكاة المستحقة", d_zak],
        ["T", "Net Cash from Operating Activities", "صافي النقد من الأنشطة التشغيلية", ops],
        ["H", "Investing Activities", "الأنشطة الاستثمارية", None],
        ["L", "Purchase of Property and Equipment", "شراء ممتلكات ومعدات", capex],
        ["T", "Net Cash used in Investing Activities", "صافي النقد المستخدم في الأنشطة الاستثمارية", investing],
        ["H", "Financing Activities", "الأنشطة التمويلية", None],
        ["L", "Net Movement in Loans", "صافي الحركة في القروض", d_loans],
        ["T", "Net Cash used in Financing Activities", "صافي النقد المستخدم في الأنشطة التمويلية", financing],
        ["S", "Net Change in Cash", "صافي التغير في النقد", net_change],
        ["L", "Cash at Beginning of Year", "النقد في بداية السنة", cash_open],
        ["S", "Cash at End of Year", "النقد في نهاية السنة", cash_close],
    ]
    return dict(columns=_cols(("kind", "", "", "text"), ("label", "Line", "البند", "text"),
                              ("label_ar", "Line (AR)", "البند عربي", "text"), ("amount", "Amount", "المبلغ", M)),
                rows=rows, meta=dict(operating=ops, investing=investing, financing=financing,
                                     net_change=net_change, opening=cash_open, closing=cash_close,
                                     reconciles=net_change == cash_close - cash_open,
                                     note="Indirect method; capex presented at cost with recoverable VAT in operating."))


def r_equity_changes(s: Session, year=YEAR, **_):
    meta = r_income_statement(s, year)["meta"]
    cap = balance(s, "3101", upto=date(year, 12, 31), side="c", entry_types_excl=())
    res = balance(s, "3102", upto=date(year, 12, 31), side="c", entry_types_excl=())
    re_open = balance(s, "3201", upto=date(year - 1, 12, 31), side="c", entry_types_excl=())
    net = meta["net_profit"]
    rows = [
        ["Opening balance 1 Jan", "الرصيد الافتتاحي", cap, res, re_open, cap + res + re_open],
        ["Net profit for the year", "صافي ربح السنة", ZERO, ZERO, net, net],
        ["Closing balance 31 Dec", "الرصيد الختامي", cap, res, re_open + net, cap + res + re_open + net],
    ]
    return dict(columns=_cols(("label", "Movement", "الحركة", "text"), ("label_ar", "", "", "text"),
                              ("capital", "Share Capital", "رأس المال", M),
                              ("reserve", "General Reserve", "الاحتياطي العام", M),
                              ("retained", "Retained Earnings", "الأرباح المبقاة", M),
                              ("total", "Total", "الإجمالي", M)),
                rows=rows, meta=dict(total=cap + res + re_open + net))


def r_general_ledger(s: Session, year=YEAR, **_):
    rows = []
    accs = balances_by_account(s, None, upto=date(year, 12, 31), entry_types_excl=())
    for code, (en, ar, typ, sub, bal) in accs.items():
        mv = balance(s, code, upto=date(year, 12, 31), since=date(year, 1, 1),
                     entry_types_excl=("CLOSING",))
        opening = bal - mv
        rows.append([code, en, ar, typ, opening, mv, bal])
    return dict(columns=_cols(("code", "Code", "الحساب", "text"), ("name", "Account", "اسم الحساب", "text"),
                              ("name_ar", "", "", "text"), ("type", "Type", "النوع", "text"),
                              ("opening", "Opening", "افتتاحي", M), ("movement", "Movement", "الحركة", M),
                              ("closing", "Closing", "ختامي", M)),
                rows=rows, meta=dict(accounts=len(rows), drill="account-statement"))


def r_vat_return(s: Session, year=YEAR, **_):
    y0, y1 = date(year, 1, 1), date(year, 12, 31)

    def dsum(col, kind):
        return D(s.execute(select(_sumcol(col)).where(m.Document.kind == kind,
                                                      m.Document.date >= y0, m.Document.date <= y1)).scalar())

    out_net, out_adj = dsum(m.Document.net, "AR_INV"), dsum(m.Document.net, "AR_CN")
    in_net, in_adj = dsum(m.Document.net, "AP_INV"), dsum(m.Document.net, "AP_DN")
    out_vat = dsum(m.Document.vat, "AR_INV") - dsum(m.Document.vat, "AR_CN")
    in_vat = dsum(m.Document.vat, "AP_INV") - dsum(m.Document.vat, "AP_DN")
    paid = D(s.execute(select(_sumcol(m.JournalLine.credit)).join(m.JournalEntry).join(m.Account)
                       .where(m.Account.code == "1102", m.JournalEntry.source == "VAT",
                              m.JournalEntry.status == "POSTED")).scalar())
    opening_vat = D(s.execute(select(_sumcol(m.JournalLine.credit - m.JournalLine.debit))
                              .join(m.JournalEntry).join(m.Account)
                              .where(m.Account.code == "2201", m.JournalEntry.entry_type == "OPENING",
                                     m.JournalEntry.status == "POSTED")).scalar())
    net_due = opening_vat + out_vat - in_vat - paid
    gl_net = balance(s, "2201", upto=y1, side="c") - balance(s, "1404", upto=y1)
    rows = [
        ["Standard-rated sales (net)", "المبيعات الخاضعة للضريبة (صافي)", out_net - out_adj, out_vat],
        ["Standard-rated purchases (net)", "المشتريات الخاضعة للضريبة (صافي)", in_net - in_adj, in_vat],
        ["Opening VAT payable", "الضريبة المستحقة الافتتاحية", None, opening_vat],
        ["Net VAT for the year", "صافي الضريبة للسنة", None, out_vat - in_vat],
        ["Settlements paid", "التسويات المدفوعة", None, -paid],
        ["Net VAT payable at year end", "صافي الضريبة المستحقة نهاية السنة", None, net_due],
    ]
    return dict(columns=_cols(("label", "Box", "البند", "text"), ("label_ar", "", "", "text"),
                              ("net", "Net Amount", "المبلغ الصافي", M), ("vat", "VAT", "الضريبة", M)),
                rows=rows, meta=dict(net_payable=net_due, gl_net=gl_net, reconciles=net_due == gl_net,
                                     note="Q4 zero-rated/exempt transport and subcontract lines documented in docs/DATASET.md. "
                                          "Demonstration return; no ZATCA integration is claimed."))


def r_zakat_working_paper(s: Session, year=YEAR, **_):
    y1 = date(year, 12, 31)
    equity_open = balance(s, "3", upto=date(year - 1, 12, 31), side="c", entry_types_excl=())
    loans = balance(s, "24", upto=y1, side="c")
    ppe = balance(s, "150", upto=y1) - balance(s, "155", upto=y1, side="c")
    base = equity_open + loans - ppe
    est = (base * D("0.025")).quantize(Decimal("0.01"))
    prov = balance(s, "9101", upto=y1, since=date(year, 1, 1))
    rows = [
        ["Equity (opening)", "حقوق الملكية (افتتاحي)", equity_open],
        ["Non-current loans", "القروض غير المتداولة", loans],
        ["Less: net fixed assets", "يخصم: صافي الأصول الثابتة", -ppe],
        ["Adjusted zakatable base", "الوعاء الزكوي المعدل", base],
        ["Zakat at 2.5%", "الزكاة بواقع 2.5%", est],
        ["Provision booked (accounting estimate)", "المخصص المرحل (تقدير محاسبي)", prov],
        ["Difference (estimate reconciliation)", "الفرق (تسوية التقدير)", prov - est],
    ]
    return dict(columns=_cols(("label", "Line", "البند", "text"), ("label_ar", "", "", "text"),
                              ("amount", "Amount", "المبلغ", M)),
                rows=rows, meta=dict(estimate=est, provision=prov, difference=prov - est,
                                     note="Simplified working paper for demonstration; not a ZATCA filing."))


# ================================================================ GL & journal

def r_journal_register(s: Session, year=YEAR, **_):
    rows = [[e.ref, e.date.isoformat(), e.entry_type, e.source, e.status, e.description,
             D(e.total), e.created_by, e.approved_by]
            for e in s.execute(select(m.JournalEntry).order_by(m.JournalEntry.date, m.JournalEntry.id)).scalars()]
    return dict(columns=_cols(("ref", "Ref", "المرجع", "text"), ("date", "Date", "التاريخ", "date"),
                              ("type", "Type", "النوع", "text"), ("source", "Source", "المصدر", "text"),
                              ("status", "Status", "الحالة", "text"), ("desc", "Description", "البيان", "text"),
                              ("total", "Total", "الإجمالي", M), ("by", "Created By", "أنشأه", "text"),
                              ("appr", "Approved By", "اعتمدته", "text")),
                rows=rows, meta=dict(count=len(rows)))


def r_account_statement(s: Session, account=None, year=YEAR, **_):
    if not account:
        return dict(columns=[], rows=[], meta=dict(error="account parameter required"))
    acc = s.execute(select(m.Account).where(m.Account.code == account)).scalars().first()
    if not acc:
        return dict(columns=[], rows=[], meta=dict(error=f"unknown account {account}"))
    lines = s.execute(
        select(m.JournalEntry, m.JournalLine).join(m.JournalEntry)
        .where(m.JournalLine.account_id == acc.id, m.JournalEntry.status == "POSTED")
        .order_by(m.JournalEntry.date, m.JournalEntry.id, m.JournalLine.line_no)).all()
    rows, bal = [], ZERO
    for e, l in lines:
        bal += D(l.debit) - D(l.credit)
        rows.append([e.date.isoformat(), e.ref, e.source, e.description, D(l.debit), D(l.credit), bal])
    return dict(columns=_cols(("date", "Date", "التاريخ", "date"), ("ref", "Ref", "المرجع", "text"),
                              ("source", "Source", "المصدر", "text"), ("desc", "Description", "البيان", "text"),
                              ("debit", "Debit", "مدين", M), ("credit", "Credit", "دائن", M),
                              ("balance", "Balance", "الرصيد", M)),
                rows=rows, meta=dict(account=account, name=acc.name_en, closing=bal))


def r_audit_trail(s: Session, **_):
    from .accounting import verify_audit_chain
    rows = [[a.id, a.ts.isoformat() if a.ts else "", a.username or "", a.action, a.entity, a.entity_id,
             (a.detail or "")[:120]] for a in
            s.execute(select(m.AuditLog).order_by(m.AuditLog.id)).scalars()]
    ok, broken = verify_audit_chain(s)
    return dict(columns=_cols(("id", "ID", "#", "int"), ("ts", "Timestamp", "الوقت", "text"),
                              ("user", "User", "المستخدم", "text"), ("action", "Action", "الإجراء", "text"),
                              ("entity", "Entity", "الكيان", "text"), ("ref", "Ref", "المرجع", "text"),
                              ("details", "Details", "التفاصيل", "text")),
                rows=rows, meta=dict(count=len(rows), chain_valid=ok, broken_at=broken))


def r_period_status(s: Session, year=YEAR, **_):
    rows = [[p.year, p.month, "LOCKED" if p.locked else "OPEN", p.locked_by or ""]
            for p in s.execute(select(m.Period).where(m.Period.year == year).order_by(m.Period.month)).scalars()]
    return dict(columns=_cols(("year", "Year", "السنة", "int"), ("month", "Month", "الشهر", "int"),
                              ("status", "Status", "الحالة", "text"), ("by", "Locked By", "أغلقها", "text")),
                rows=rows, meta={})


# ================================================================ AR / AP

def _party_docs(session, kind_prefix):
    by_party = defaultdict(list)
    for doc, amt in _open_docs(session, kind_prefix):
        party = doc.customer.name_en if doc.customer_id else doc.supplier.name_en
        by_party[party].append((doc, amt))
    return by_party


def r_ar_aging(s: Session, year=YEAR, **_):
    as_of = date(year, 12, 31)
    by_party = _party_docs(s, "AR")
    rows, tot = [], [ZERO] * 6
    for party, items in sorted(by_party.items()):
        b = [ZERO] * 5
        for doc, amt in items:
            days = (as_of - (doc.due_date or doc.date)).days
            i = 0 if days <= 0 else 1 if days <= 30 else 2 if days <= 60 else 3 if days <= 90 else 4
            b[i] += amt
        rows.append([party, *b, sum(b)])
        for i in range(5):
            tot[i] += b[i]
        tot[5] += sum(b)
    return dict(columns=_cols(("party", "Customer", "العميل", "text"), ("cur", "Current", "جارٍ", M),
                              ("b1", "1-30", "1-30", M), ("b2", "31-60", "31-60", M),
                              ("b3", "61-90", "61-90", M), ("b4", "90+", "أكثر من 90", M),
                              ("total", "Total", "الإجمالي", M)),
                rows=rows, meta=dict(total=tot[5], gl=balance(s, "1201", upto=as_of),
                                     reconciles=tot[5] == balance(s, "1201", upto=as_of)))


def r_ap_aging(s: Session, year=YEAR, **_):
    as_of = date(year, 12, 31)
    by_party = _party_docs(s, "AP")
    rows, tot = [], [ZERO] * 6
    for party, items in sorted(by_party.items()):
        b = [ZERO] * 5
        for doc, amt in items:
            days = (as_of - (doc.due_date or doc.date)).days
            i = 0 if days <= 0 else 1 if days <= 30 else 2 if days <= 60 else 3 if days <= 90 else 4
            b[i] += amt
        rows.append([party, *b, sum(b)])
        for i in range(5):
            tot[i] += b[i]
        tot[5] += sum(b)
    return dict(columns=_cols(("party", "Supplier", "المورد", "text"), ("cur", "Current", "جارٍ", M),
                              ("b1", "1-30", "1-30", M), ("b2", "31-60", "31-60", M),
                              ("b3", "61-90", "61-90", M), ("b4", "90+", "أكثر من 90", M),
                              ("total", "Total", "الإجمالي", M)),
                rows=rows, meta=dict(total=tot[5], gl=balance(s, "2101", upto=as_of, side="c"),
                                     reconciles=tot[5] == balance(s, "2101", upto=as_of, side="c")))


def _open_items(s, kind_prefix, year):
    rows = []
    for doc, amt in _open_docs(s, kind_prefix):
        party = doc.customer.name_en if doc.customer_id else doc.supplier.name_en
        rows.append([doc.number, doc.date.isoformat(), (doc.due_date or doc.date).isoformat(),
                     party, doc.kind, D(doc.gross), amt])
    tot = sum(r[6] for r in rows)
    return dict(columns=_cols(("num", "Document", "المستند", "text"), ("date", "Date", "التاريخ", "date"),
                              ("due", "Due", "الاستحقاق", "date"), ("party", "Party", "الطرف", "text"),
                              ("kind", "Kind", "النوع", "text"), ("gross", "Gross", "الإجمالي", M),
                              ("open", "Open", "المتبقي", M)),
                rows=rows, meta=dict(total_open=tot))


def r_ar_open(s, year=YEAR, **kw):
    return _open_items(s, "AR", year)


def r_ap_open(s, year=YEAR, **kw):
    return _open_items(s, "AP", year)


def r_customer_statement(s: Session, customer=None, year=YEAR, **_):
    if not customer:
        cust = s.execute(select(m.Customer)).scalars().first()
    else:
        cust = s.execute(select(m.Customer).where(m.Customer.code == customer)).scalars().first()
    if not cust:
        return dict(columns=[], rows=[], meta=dict(error="unknown customer"))
    docs = s.execute(select(m.Document).where(m.Document.customer_id == cust.id)
                     .order_by(m.Document.date)).scalars().all()
    pays = s.execute(select(m.Payment).where(m.Payment.customer_id == cust.id)
                     .order_by(m.Payment.date)).scalars().all()
    events = [(d.date, d.number, d.kind, D(d.gross), ZERO) for d in docs] + \
             [(p.date, p.number, "RECEIPT", ZERO, D(p.amount)) for p in pays]
    events.sort()
    rows, bal = [], ZERO
    for d, num, kind, dr, cr in events:
        bal += dr - cr if kind == "AR_INV" else -(dr - cr) if kind == "AR_CN" else -(dr + cr - ZERO) if False else -cr + dr * 0
        if kind == "AR_INV":
            bal = bal  # already applied
        rows.append([d.isoformat(), num, kind, dr if kind != "RECEIPT" else ZERO,
                     cr if kind == "RECEIPT" else (dr if kind == "AR_CN" else ZERO), bal])
    return dict(columns=_cols(("date", "Date", "التاريخ", "date"), ("num", "Document", "المستند", "text"),
                              ("kind", "Kind", "النوع", "text"), ("debit", "Billed", "مفوتر", M),
                              ("credit", "Settled", "مسدد", M), ("balance", "Balance", "الرصيد", M)),
                rows=rows, meta=dict(customer=cust.name_en, closing=bal))


def _customer_names(s):
    return {c.id: c.name_en for c in s.execute(select(m.Customer)).scalars()}


def _supplier_names(s):
    return {c.id: c.name_en for c in s.execute(select(m.Supplier)).scalars()}


def r_ar_receipts(s: Session, year=YEAR, **_):
    names = _customer_names(s)
    rows = [[p.number, p.date.isoformat(), names.get(p.customer_id, ""),
             D(p.amount), p.method] for p in
            s.execute(select(m.Payment).where(m.Payment.kind == "AR_RECEIPT").order_by(m.Payment.date)).scalars()]
    tot = sum(r[3] for r in rows)
    return dict(columns=_cols(("num", "Receipt", "السند", "text"), ("date", "Date", "التاريخ", "date"),
                              ("cust", "Customer", "العميل", "text"), ("amount", "Amount", "المبلغ", M),
                              ("method", "Method", "الطريقة", "text")),
                rows=rows, meta=dict(total=tot, count=len(rows)))


def r_ap_payments(s: Session, year=YEAR, **_):
    names = _supplier_names(s)
    rows = [[p.number, p.date.isoformat(), names.get(p.supplier_id, ""),
             D(p.amount), p.method] for p in
            s.execute(select(m.Payment).where(m.Payment.kind == "AP_PAYMENT").order_by(m.Payment.date)).scalars()]
    tot = sum(r[3] for r in rows)
    return dict(columns=_cols(("num", "Payment", "السند", "text"), ("date", "Date", "التاريخ", "date"),
                              ("sup", "Supplier", "المورد", "text"), ("amount", "Amount", "المبلغ", M),
                              ("method", "Method", "الطريقة", "text")),
                rows=rows, meta=dict(total=tot, count=len(rows)))


def r_revenue_by_customer(s: Session, year=YEAR, **_):
    rows = [[n, D(v)] for n, v in s.execute(
        select(m.Customer.name_en, _sumcol(m.Document.net))
        .join(m.Document, m.Document.customer_id == m.Customer.id)
        .where(m.Document.kind == "AR_INV").group_by(m.Customer.id)
        .order_by(func.sum(m.Document.net).desc()))]
    tot = sum(r[1] for r in rows)
    return dict(columns=_cols(("cust", "Customer", "العميل", "text"), ("net", "Net Revenue", "صافي الإيراد", M)),
                rows=rows, meta=dict(total=tot))


def r_revenue_by_stream(s: Session, year=YEAR, **_):
    y0, y1 = date(year, 1, 1), date(year, 12, 31)
    accs = balances_by_account(s, "41", upto=y1, side="c", since=y0)
    rows = [[code, en, ar, v] for code, (en, ar, *_, v) in accs.items()]
    return dict(columns=_cols(("code", "Account", "الحساب", "text"), ("stream", "Stream", "النشاط", "text"),
                              ("ar", "", "", "text"), ("net", "Net Revenue", "صافي الإيراد", M)),
                rows=rows, meta=dict(total=sum(r[3] for r in rows)))


def r_supplier_statement(s: Session, supplier=None, year=YEAR, **_):
    sup = (s.execute(select(m.Supplier).where(m.Supplier.code == supplier)).scalars().first() if supplier
           else s.execute(select(m.Supplier)).scalars().first())
    if not sup:
        return dict(columns=[], rows=[], meta=dict(error="unknown supplier"))
    docs = s.execute(select(m.Document).where(m.Document.supplier_id == sup.id)
                     .order_by(m.Document.date)).scalars().all()
    pays = s.execute(select(m.Payment).where(m.Payment.supplier_id == sup.id)
                     .order_by(m.Payment.date)).scalars().all()
    events = [(d.date, d.number, d.kind, D(d.gross)) for d in docs] + \
             [(p.date, p.number, "PAYMENT", -D(p.amount)) for p in pays]
    events.sort()
    rows, bal = [], ZERO
    for d, num, kind, amt in events:
        bal += amt if kind == "AP_INV" else -amt if kind == "AP_DN" else amt
        rows.append([d.isoformat(), num, kind, amt if kind != "PAYMENT" else -amt, bal])
    return dict(columns=_cols(("date", "Date", "التاريخ", "date"), ("num", "Document", "المستند", "text"),
                              ("kind", "Kind", "النوع", "text"), ("amount", "Amount", "المبلغ", M),
                              ("balance", "Balance", "الرصيد", M)),
                rows=rows, meta=dict(supplier=sup.name_en, closing=bal))


# ---- clean re-implementation (overrides the draft above)
def r_customer_statement(s: Session, customer=None, year=YEAR, **_):
    cust = (s.execute(select(m.Customer).where(m.Customer.code == customer)).scalars().first() if customer
            else s.execute(select(m.Customer)).scalars().first())
    if not cust:
        return dict(columns=[], rows=[], meta=dict(error="unknown customer"))
    docs = s.execute(select(m.Document).where(m.Document.customer_id == cust.id)
                     .order_by(m.Document.date)).scalars().all()
    pays = s.execute(select(m.Payment).where(m.Payment.customer_id == cust.id)
                     .order_by(m.Payment.date)).scalars().all()
    events = ([(d.date, d.number, d.kind, D(d.gross), ZERO) for d in docs]
              + [(p.date, p.number, "RECEIPT", ZERO, D(p.amount)) for p in pays])
    events.sort(key=lambda x: (x[0], x[1]))
    rows, bal = [], ZERO
    for d, num, kind, dr, cr in events:
        if kind == "AR_INV":
            bal += dr
        else:
            bal -= dr if kind == "AR_CN" else cr
        rows.append([d.isoformat(), num, kind, dr if kind == "AR_INV" else ZERO,
                     cr if kind == "RECEIPT" else (dr if kind == "AR_CN" else ZERO), bal])
    return dict(columns=_cols(("date", "Date", "التاريخ", "date"), ("num", "Document", "المستند", "text"),
                              ("kind", "Kind", "النوع", "text"), ("debit", "Billed", "مفوتر", M),
                              ("credit", "Settled", "مسدد", M), ("balance", "Balance", "الرصيد", M)),
                rows=rows, meta=dict(customer=cust.name_en, closing=bal))


# ================================================================ projects & cost

def r_project_pl(s: Session, year=YEAR, **_):
    y0, y1 = date(year, 1, 1), date(year, 12, 31)
    rows = []
    for p in s.execute(select(m.Project)).scalars():
        rev = D(s.execute(select(_sumcol(m.JournalLine.credit - m.JournalLine.debit))
                          .join(m.JournalEntry).join(m.Account)
                          .where(m.JournalLine.project_id == p.id, m.Account.type == "REVENUE",
                                 m.JournalEntry.status == "POSTED", m.JournalEntry.entry_type != "CLOSING")).scalar())
        cost = D(s.execute(select(_sumcol(m.JournalLine.debit - m.JournalLine.credit))
                           .join(m.JournalEntry).join(m.Account)
                           .where(m.JournalLine.project_id == p.id, m.Account.type == "COST_OF_REVENUE",
                                  m.JournalEntry.status == "POSTED", m.JournalEntry.entry_type != "CLOSING")).scalar())
        margin = rev - cost
        rows.append([p.code, p.name_en, rev, cost, margin, float(margin / rev * 100) if rev else 0.0])
    return dict(columns=_cols(("code", "Code", "الرمز", "text"), ("name", "Project", "المشروع", "text"),
                              ("rev", "Revenue", "الإيراد", M), ("cost", "Direct Cost", "التكلفة المباشرة", M),
                              ("margin", "Margin", "الهامش", M), ("pct", "Margin %", "الهامش %", "pct")),
                rows=rows, meta=dict(total_revenue=sum(r[2] for r in rows), total_cost=sum(r[3] for r in rows)))


def r_cost_by_category(s: Session, year=YEAR, **_):
    y0, y1 = date(year, 1, 1), date(year, 12, 31)
    accs = balances_by_account(s, "51", upto=y1, since=y0)
    rows = [[code, en, ar, v] for code, (en, ar, *_, v) in accs.items()]
    return dict(columns=_cols(("code", "Account", "الحساب", "text"), ("cat", "Category", "الفئة", "text"),
                              ("ar", "", "", "text"), ("amount", "Amount", "المبلغ", M)),
                rows=rows, meta=dict(total=sum(r[3] for r in rows)))


def r_cost_center(s: Session, year=YEAR, **_):
    y0, y1 = date(year, 1, 1), date(year, 12, 31)
    rows = []
    for cc in s.execute(select(m.CostCenter)).scalars():
        amt = D(s.execute(select(_sumcol(m.JournalLine.debit - m.JournalLine.credit))
                          .join(m.JournalEntry).join(m.Account)
                          .where(m.JournalLine.cost_center_id == cc.id,
                                 m.Account.type.in_(("COST_OF_REVENUE", "OPEX")),
                                 m.JournalEntry.status == "POSTED", m.JournalEntry.entry_type != "CLOSING")).scalar())
        rows.append([cc.code, cc.name_en, cc.name_ar, amt])
    return dict(columns=_cols(("code", "Code", "الرمز", "text"), ("name", "Cost Center", "مركز التكلفة", "text"),
                              ("ar", "", "", "text"), ("amount", "Cost", "التكلفة", M)),
                rows=rows, meta=dict(total=sum(r[3] for r in rows)))


def r_monthly_trend(s: Session, year=YEAR, **_):
    rev = monthly_series(s, "41", year, side="c")
    dc = monthly_series(s, "51", year)
    ox = monthly_series(s, "61", year)
    rows = [[f"{year}-{i+1:02d}", rev[i], dc[i], ox[i], rev[i] - dc[i] - ox[i]] for i in range(12)]
    return dict(columns=_cols(("month", "Month", "الشهر", "text"), ("rev", "Revenue", "الإيراد", M),
                              ("dc", "Direct Costs", "التكاليف المباشرة", M), ("ox", "Opex", "التشغيلية", M),
                              ("ebitda", "EBITDA", "الإيبيتدا", M)),
                rows=rows, meta={})


# ================================================================ budget & scenarios

def r_budget_vs_actual(s: Session, year=YEAR, **_):
    y0, y1 = date(year, 1, 1), date(year, 12, 31)
    budget = defaultdict(Decimal)
    for code, amt in s.execute(select(m.Budget.account_code, _sumcol(m.Budget.amount))
                               .where(m.Budget.year == year).group_by(m.Budget.account_code)):
        budget[code] = D(amt)
    rows = []
    for code in sorted(budget):
        actual = balance(s, code, upto=y1, since=y0)
        if s.execute(select(m.Account.type).where(m.Account.code == code)).scalar() in ("REVENUE", "OTHER_INCOME"):
            actual = -actual
        rows.append([code, budget[code], actual, actual - budget[code],
                     float((actual - budget[code]) / budget[code] * 100) if budget[code] else 0.0])
    return dict(columns=_cols(("code", "Account", "الحساب", "text"), ("budget", "Budget", "الموازنة", M),
                              ("actual", "Actual", "الفعلي", M), ("var", "Variance", "الانحراف", M),
                              ("pct", "Var %", "%", "pct")),
                rows=rows, meta=dict(total_budget=sum(r[1] for r in rows),
                                     total_actual=sum(r[2] for r in rows)))


def r_scenarios(s: Session, year=YEAR, **_):
    from .forecast import scenario_pl
    sc = scenario_pl(s, year)
    rows = [[x["name_en"], x["assumptions"]["revenue_growth"], x["revenue"], x["ebitda"], x["net_profit"]] for x in sc]
    return dict(columns=_cols(("sc", "Scenario", "السيناريو", "text"), ("growth", "Rev Growth", "نمو الإيراد", "pct"),
                              ("rev", "Revenue", "الإيراد", M), ("ebitda", "EBITDA", "الإيبيتدا", M),
                              ("net", "Net Profit", "صافي الربح", M)),
                rows=rows, meta=dict(detail=sc))


def r_forecast_13w(s: Session, year=YEAR, **_):
    from .forecast import thirteen_week_forecast
    fc = thirteen_week_forecast(s, year=year)
    rows = [[w["week"], w["start"], w["opening"], w["receipts"], w["payments"], w["closing"]] for w in fc["weeks"]]
    return dict(columns=_cols(("week", "Week", "الأسبوع", "int"), ("start", "Start", "البداية", "date"),
                              ("open", "Opening", "افتتاحي", M), ("in", "Receipts", "المقبوضات", M),
                              ("out", "Payments", "المدفوعات", M), ("close", "Closing", "ختامي", M)),
                rows=rows, meta=dict(warnings=fc["warnings"], min_balance=fc["min_balance"],
                                     opening=fc["opening_cash"], notes=fc["notes"]))


# ================================================================ assets & inventory

def r_fa_register(s: Session, **_):
    rows = []
    for a in s.execute(select(m.FixedAsset)).scalars():
        dep = D(s.execute(select(_sumcol(m.DepreciationLine.amount))
                          .where(m.DepreciationLine.asset_id == a.id)).scalar())
        accum = D(a.opening_accum) + dep
        rows.append([a.code, a.name, a.category.cost_account if a.category else "",
                     a.acquisition_date.isoformat() if a.acquisition_date else "", D(a.cost), accum,
                     D(a.cost) - accum, a.status])
    return dict(columns=_cols(("code", "Asset", "الأصل", "text"), ("name", "Name", "الاسم", "text"),
                              ("acc", "GL Cost Account", "حساب التكلفة", "text"),
                              ("acq", "Acquired", "الاقتناء", "date"), ("cost", "Cost", "التكلفة", M),
                              ("accum", "Accum. Dep.", "مجمع الإهلاك", M), ("nbv", "NBV", "القيمة الدفترية", M),
                              ("status", "Status", "الحالة", "text")),
                rows=rows, meta=dict(total_cost=sum(r[4] for r in rows), total_nbv=sum(r[6] for r in rows)))


def r_dep_schedule(s: Session, year=YEAR, **_):
    rows = []
    for a in s.execute(select(m.FixedAsset)).scalars():
        per = [ZERO] * 12
        for line in s.execute(select(m.DepreciationLine).where(m.DepreciationLine.asset_id == a.id,
                                                               m.DepreciationLine.year == year)).scalars():
            per[line.month - 1] += D(line.amount)
        if any(per):
            rows.append([a.code, a.name, *per, sum(per)])
    return dict(columns=_cols(("code", "Asset", "الأصل", "text"), ("name", "Name", "الاسم", "text"),
                              *[(f"m{i}", f"M{i}", f"ش{i}", M) for i in range(1, 13)],
                              ("total", "FY Total", "إجمالي السنة", M)),
                rows=rows, meta=dict(total=sum(r[14] for r in rows)))


def r_inventory_valuation(s: Session, **_):
    rows = []
    for it in s.execute(select(m.InventoryItem)).scalars():
        qty = s.execute(select(func.coalesce(func.sum(
            m.InventoryMovement.qty * (1 if m.InventoryMovement.kind != "ISSUE" else -1)), 0))
            .where(m.InventoryMovement.item_id == it.id)).scalar()
        val = D(s.execute(select(_sumcol(m.InventoryMovement.value))
                          .where(m.InventoryMovement.item_id == it.id)).scalar())
        rows.append([it.sku, it.name_en, it.name_ar, it.gl_code, round(float(qty or 0), 3), val])
    return dict(columns=_cols(("sku", "SKU", "الصنف", "text"), ("name", "Item", "الصنف", "text"),
                              ("ar", "", "", "text"), ("gl", "GL Account", "الحساب", "text"),
                              ("qty", "Qty on Hand", "الكمية", "text"), ("value", "Value", "القيمة", M)),
                rows=rows, meta=dict(total=sum(r[5] for r in rows)))


def r_inventory_movements(s: Session, year=YEAR, **_):
    rows = [[mv.date.isoformat(), it.sku, mv.kind, mv.qty, D(mv.value), mv.reference or ""]
            for mv, it in s.execute(select(m.InventoryMovement, m.InventoryItem)
                                    .join(m.InventoryItem).order_by(m.InventoryMovement.date)).all()]
    return dict(columns=_cols(("date", "Date", "التاريخ", "date"), ("sku", "SKU", "الصنف", "text"),
                              ("kind", "Kind", "النوع", "text"), ("qty", "Qty", "الكمية", "text"),
                              ("value", "Value", "القيمة", M), ("ref", "Reference", "المرجع", "text")),
                rows=rows, meta=dict(count=len(rows)))


# ================================================================ banking & treasury

def r_cash_position(s: Session, year=YEAR, **_):
    y1 = date(year, 12, 31)
    rows = []
    for ba in s.execute(select(m.BankAccount)).scalars():
        bal = balance(s, ba.gl_code, upto=y1)
        rows.append([ba.code, ba.name, ba.bank or "", ba.gl_code, bal])
    petty = balance(s, "1101", upto=y1)
    rows.append(["PC", "Petty Cash", "", "1101", petty])
    return dict(columns=_cols(("code", "Code", "الرمز", "text"), ("name", "Account", "الحساب", "text"),
                              ("bank", "Bank", "البنك", "text"), ("gl", "GL", "الحساب الدفتري", "text"),
                              ("bal", "Balance", "الرصيد", M)),
                rows=rows, meta=dict(total=sum(r[4] for r in rows)))


def r_bank_book(s: Session, account="1102", year=YEAR, **_):
    return r_account_statement(s, account=account, year=year)


def r_bank_recon(s: Session, year=YEAR, **_):
    rows = []
    for line in s.execute(select(m.BankStatementLine)).scalars():
        rows.append([line.date.isoformat(), line.bank_account_id, line.description or "",
                     D(line.amount), line.reference or "", "MATCHED" if line.matched else "UNMATCHED"])
    matched = sum(1 for r in rows if r[5] == "MATCHED")
    return dict(columns=_cols(("date", "Date", "التاريخ", "date"), ("ba", "Bank Account", "الحساب", "int"),
                              ("desc", "Description", "البيان", "text"), ("amount", "Amount", "المبلغ", M),
                              ("ref", "Reference", "المرجع", "text"), ("status", "Status", "الحالة", "text")),
                rows=rows, meta=dict(total=len(rows), matched=matched, unmatched=len(rows) - matched))


def r_loan_schedule(s: Session, year=YEAR, **_):
    y1 = date(year, 12, 31)
    rows = []
    for ln in s.execute(select(m.Loan)).scalars():
        closing = balance(s, ln.gl_code, upto=y1, side="c")
        paid = D(ln.opening_balance) - closing
        rows.append([ln.name, ln.lender or "", ln.gl_code, D(ln.original_principal or 0),
                     D(ln.opening_balance), paid, closing, ln.rate])
    rv = balance(s, "2403", upto=y1, side="c")
    rows.append(["Revolving Murabaha Facility", "Al-Rajhi (demo)", "2403", ZERO, ZERO, ZERO, rv, None])
    return dict(columns=_cols(("name", "Loan", "القرض", "text"), ("lender", "Lender", "المقرض", "text"),
                              ("gl", "GL", "الحساب", "text"), ("orig", "Original Principal", "الأصل", M),
                              ("open", "Opening", "افتتاحي", M), ("paid", "Repaid", "المسدد", M),
                              ("close", "Closing", "ختامي", M), ("rate", "Rate", "المعدل", "text")),
                rows=rows, meta=dict(total_closing=sum(r[6] for r in rows),
                                     note="The revolving facility was drawn 1.45M SAR and fully repaid within the year."))


def r_payroll_summary(s: Session, year=YEAR, **_):
    y0, y1 = date(year, 1, 1), date(year, 12, 31)
    direct = monthly_series(s, "5102", year)
    admin = monthly_series(s, "6101", year)
    rows = [[f"{year}-{i+1:02d}", direct[i], admin[i], direct[i] + admin[i]] for i in range(12)]
    return dict(columns=_cols(("month", "Month", "الشهر", "text"), ("direct", "Direct Labor", "العمالة المباشرة", M),
                              ("admin", "Admin Salaries", "الرواتب الإدارية", M), ("total", "Total", "الإجمالي", M)),
                rows=rows, meta=dict(total=sum(r[3] for r in rows)))


def r_document_register(s: Session, year=YEAR, **_):
    rows = [[d.number, d.kind, d.date.isoformat(),
             d.customer.name_en if d.customer_id else (d.supplier.name_en if d.supplier_id else ""),
             D(d.net), D(d.vat), D(d.gross), d.status] for d in
            s.execute(select(m.Document).order_by(m.Document.date, m.Document.number)).scalars()]
    return dict(columns=_cols(("num", "Number", "الرقم", "text"), ("kind", "Kind", "النوع", "text"),
                              ("date", "Date", "التاريخ", "date"), ("party", "Party", "الطرف", "text"),
                              ("net", "Net", "الصافي", M), ("vat", "VAT", "الضريبة", M),
                              ("gross", "Gross", "الإجمالي", M), ("status", "Status", "الحالة", "text")),
                rows=rows, meta=dict(count=len(rows)))


def r_recurring(s: Session, **_):
    rows = [[r.id, r.name, r.description, r.day, r.start_date.isoformat(), r.end_date.isoformat()]
            for r in s.execute(select(m.RecurringEntry)).scalars()]
    return dict(columns=_cols(("id", "ID", "#", "int"), ("name", "Name", "الاسم", "text"),
                              ("desc", "Description", "البيان", "text"), ("day", "Day", "اليوم", "int"),
                              ("from", "From", "من", "date"), ("to", "To", "إلى", "date")),
                rows=rows, meta=dict(count=len(rows)))


def r_pending_approvals(s: Session, **_):
    from .accounting import required_roles
    rows = []
    for e in s.execute(select(m.JournalEntry).where(m.JournalEntry.status.in_(("SUBMITTED", "DRAFT")))).scalars():
        rows.append([e.ref, e.date.isoformat(), e.status, e.description, D(e.total),
                     ", ".join(required_roles(e)) if e.status == "SUBMITTED" else ""])
    return dict(columns=_cols(("ref", "Ref", "المرجع", "text"), ("date", "Date", "التاريخ", "date"),
                              ("status", "Status", "الحالة", "text"), ("desc", "Description", "البيان", "text"),
                              ("total", "Total", "الإجمالي", M), ("roles", "Approver Roles", "الأدوار", "text")),
                rows=rows, meta=dict(count=len(rows)))


def r_kpi_pack(s: Session, year=YEAR, **_):
    from .kpis import compute_kpis
    ks = compute_kpis(s, year)
    rows = [[k["name_en"], k["name_ar"], k["value"], k["unit"], k["formula"],
             k["previous"], k["variance"], k["indicator"], k["explanation"]] for k in ks]
    return dict(columns=_cols(("name", "KPI", "المؤشر", "text"), ("ar", "", "", "text"),
                              ("value", "Value", "القيمة", "text"), ("unit", "Unit", "الوحدة", "text"),
                              ("formula", "Formula", "المعادلة", "text"), ("prev", "Previous", "السابق", "text"),
                              ("var", "Variance", "الانحراف", "text"), ("ind", "Trend", "الاتجاه", "text"),
                              ("expl", "Explanation", "الشرح", "text")),
                rows=rows, meta=dict(count=len(rows)))


# ================================================================ registry

REGISTRY = {
    # the 8 financial statements
    "trial-balance": ("Financial Statements", "Trial Balance", "ميزان المراجعة", r_trial_balance),
    "income-statement": ("Financial Statements", "Income Statement", "قائمة الدخل", r_income_statement),
    "balance-sheet": ("Financial Statements", "Balance Sheet", "قائمة المركز المالي", r_balance_sheet),
    "cash-flow": ("Financial Statements", "Cash Flow Statement", "قائمة التدفقات النقدية", r_cash_flow),
    "equity-changes": ("Financial Statements", "Statement of Changes in Equity", "قائمة التغير في حقوق الملكية", r_equity_changes),
    "general-ledger": ("Financial Statements", "General Ledger Summary", "ملخص دفتر الأستاذ", r_general_ledger),
    "vat-return": ("Financial Statements", "VAT Return (Demonstration)", "إقرار ضريبة القيمة المضافة", r_vat_return),
    "zakat-working-paper": ("Financial Statements", "Zakat Working Paper", "ورقة عمل الزكاة", r_zakat_working_paper),
    # GL & journals
    "journal-register": ("General Ledger", "Journal Register", "سجل القيود", r_journal_register),
    "account-statement": ("General Ledger", "Account Statement (drill-down)", "كشف حساب", r_account_statement),
    "audit-trail": ("Governance", "Audit Trail", "سجل التدقيق", r_audit_trail),
    "period-status": ("General Ledger", "Period Status and Locks", "حالة الفترات", r_period_status),
    "pending-approvals": ("Governance", "Pending Approvals", "اعتمادات معلقة", r_pending_approvals),
    "recurring-entries": ("General Ledger", "Recurring Entries", "القيود المتكررة", r_recurring),
    # AR
    "ar-aging": ("Receivables", "AR Aging", "أعمار ذمم العملاء", r_ar_aging),
    "ar-open-items": ("Receivables", "AR Open Items", "الذمم المفتوحة للعملاء", r_ar_open),
    "customer-statement": ("Receivables", "Customer Statement", "كشف حساب عميل", r_customer_statement),
    "ar-receipts": ("Receivables", "AR Receipts Register", "سجل سندات القبض", r_ar_receipts),
    "revenue-by-customer": ("Receivables", "Revenue by Customer", "الإيرادات حسب العميل", r_revenue_by_customer),
    "revenue-by-stream": ("Receivables", "Revenue by Stream", "الإيرادات حسب النشاط", r_revenue_by_stream),
    # AP
    "ap-aging": ("Payables", "AP Aging", "أعمار ذمم الموردين", r_ap_aging),
    "ap-open-items": ("Payables", "AP Open Items", "الذمم المفتوحة للموردين", r_ap_open),
    "supplier-statement": ("Payables", "Supplier Statement", "كشف حساب مورد", r_supplier_statement),
    "ap-payments": ("Payables", "AP Payments Register", "سجل سندات الصرف", r_ap_payments),
    # projects & cost
    "project-pl": ("Projects", "Project Profitability", "ربحية المشاريع", r_project_pl),
    "cost-by-category": ("Projects", "Direct Cost by Category", "التكاليف المباشرة حسب الفئة", r_cost_by_category),
    "cost-center-report": ("Projects", "Cost Center Report", "تقرير مراكز التكلفة", r_cost_center),
    "monthly-trend": ("Projects", "Monthly Revenue and Cost Trend", "الاتجاه الشهري", r_monthly_trend),
    # budget & scenarios
    "budget-vs-actual": ("Budgeting", "Budget vs Actual", "الموازنة مقابل الفعلي", r_budget_vs_actual),
    "scenario-comparison": ("Budgeting", "Scenario Comparison FY2026", "مقارنة السيناريوهات", r_scenarios),
    "forecast-13-week": ("Treasury", "13-Week Cash Forecast", "توقع النقدية لـ13 أسبوعاً", r_forecast_13w),
    # assets & inventory
    "fixed-asset-register": ("Fixed Assets", "Fixed Asset Register", "سجل الأصول الثابتة", r_fa_register),
    "depreciation-schedule": ("Fixed Assets", "Depreciation Schedule", "جدول الإهلاك", r_dep_schedule),
    "inventory-valuation": ("Inventory", "Inventory Valuation", "تقييم المخزون", r_inventory_valuation),
    "inventory-movements": ("Inventory", "Inventory Movements", "حركات المخزون", r_inventory_movements),
    # banking & treasury
    "cash-position": ("Treasury", "Cash Position", "المركز النقدي", r_cash_position),
    "bank-book": ("Treasury", "Bank Book", "دفتر البنك", r_bank_book),
    "bank-reconciliation": ("Treasury", "Bank Reconciliation", "التسوية البنكية", r_bank_recon),
    "loan-schedule": ("Treasury", "Loan Schedule", "جدول القروض", r_loan_schedule),
    # tax & payroll
    "payroll-summary": ("Payroll", "Payroll Summary", "ملخص الرواتب", r_payroll_summary),
    "document-register": ("Tax", "Document Register (VAT detail)", "سجل المستندات", r_document_register),
    # KPIs
    "kpi-pack": ("Dashboard", "KPI Pack", "حزمة مؤشرات الأداء", r_kpi_pack),
}

TITLES = {k: (g, en, ar) for k, (g, en, ar, _) in REGISTRY.items()}


def run_report(session: Session, key: str, **params):
    group, en, ar, fn = REGISTRY[key]
    result = fn(session, **params)
    return dict(key=key, group=group, title_en=en, title_ar=ar, **result)
