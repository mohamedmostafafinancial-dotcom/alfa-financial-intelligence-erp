"""Phase 2 report registry (~40 enterprise reports) in the standard shape.

Every report returns dict(key, group, title_en, title_ar, columns=[{key,en,ar,fmt}], rows, meta)
so the existing exports.to_excel / exports.to_pdf work unchanged. Figures come from the Phase 2
engines (group ledger, FX, IFRS, modeling, corporate finance, contracting, catering, treasury,
compliance) - nothing is invented.
"""
from datetime import date

from sqlalchemy import select

from .. import models as m
from . import models as p
from .core import cols, report
from . import compliance, contracting, catering, corpfin, group, ifrs, modeling, security2, treasury

M, T, I = "money", "text", "int"
AS_OF = date(2025, 12, 31)
IFRS_AS_OF = date(2026, 12, 31)


def acct_names(s, code):
    from .core import acct_info
    en, ar, _, _ = acct_info(s, code)
    return en, ar


# ---- group / multi-company --------------------------------------------------------------------------------------
def r_entities(s, **_):
    rows = [[e.code, e.name_en, e.name_ar, e.functional_ccy, f"{e.ownership_pct:g}", "Yes" if e.is_parent else "No"]
            for e in group.entities(s)]
    return report("p2_entities", "Group", "Group Entities", "كيانات المجموعة",
                  cols(("code", "Code", "الكود", T), ("name_en", "Name (EN)", "الاسم (إنجليزي)", T),
                       ("name_ar", "Name (AR)", "الاسم (عربي)", T), ("ccy", "Currency", "العملة", T),
                       ("own", "Ownership %", "نسبة الملكية", T), ("parent", "Parent", "الشركة الأم", T)),
                  rows)


def r_entity_tb(s, entity="ALFA", **_):
    ent = s.execute(select(p.Entity).where(p.Entity.code == entity)).scalars().first()
    if not ent:
        raise KeyError(f"Unknown entity {entity}")
    tb = group.entity_tb(s, ent, AS_OF, AS_OF.year)
    rows = [[a, *acct_names(s, a), b] for a, b in sorted(tb.items())]
    return report("p2_entity_tb", "Group", f"Trial Balance - {ent.name_en}", f"ميزان مراجعة - {ent.name_ar}",
                  cols(("account", "Account", "الحساب", T), ("en", "Name (EN)", "الاسم (إنجليزي)", T),
                       ("ar", "Name (AR)", "الاسم (عربي)", T), ("balance", "Balance (Dr+)", "الرصيد (مدين+)", M)),
                  rows, meta=dict(entity=ent.code, currency=ent.functional_ccy, as_of=str(AS_OF)))


def r_ic_reconciliation(s, **_):
    rows = [[r["ic_ref"], r["creditor"], r["debtor"], r["currency"], r["receivable"], r["payable"],
             r["difference"], r["status"]] for r in group.ic_reconciliation(s, AS_OF)]
    return report("p2_ic_reconciliation", "Group", "Intercompany Reconciliation", "مطابقة الحسابات البينية",
                  cols(("ref", "IC Ref", "المرجع", T), ("creditor", "Creditor", "الدائن", T),
                       ("debtor", "Debtor", "المدين", T), ("ccy", "Currency", "العملة", T),
                       ("rec", "Receivable", "ذمة مدينة", M), ("pay", "Payable", "ذمة دائنة", M),
                       ("diff", "Difference", "الفرق", M), ("status", "Status", "الحالة", T)),
                  rows, meta=dict(note_en="IC-002 carries a deliberate 5,000 SAR unmatched difference for demonstration.",
                                  note_ar="البند IC-002 يتضمن فرقاً غير مطابق قدره 5,000 ريال عمداً لأغراض العرض."))


def r_consolidated_is(s, **_):
    c = group.consolidate(s, AS_OF)
    pl = [("REVENUE", "Revenue", "الإيرادات"), ("COST_OF_REVENUE", "Cost of revenue", "تكلفة الإيرادات"),
          ("OPEX", "Operating expenses", "المصروفات التشغيلية"), ("OTHER_INCOME", "Other income", "إيرادات أخرى"),
          ("FINANCE_COST", "Finance cost", "تكاليف التمويل"), ("ZAKAT_TAX", "Zakat & tax", "الزكاة والضريبة")]
    rows = [[lbl_en, lbl_ar, -c["sections"][t]] for t, lbl_en, lbl_ar in pl]
    rows.append(["Net profit (group)", "صافي ربح المجموعة", c["net_profit"]])
    rows.append(["Attributable to NCI", "حصة الأقلية", c["nci_profit"]])
    rows.append(["Attributable to owners", "حصة المالكين", c["owners_profit"]])
    return report("p2_consolidated_is", "Group", "Consolidated Income Statement (FY2025)",
                  "قائمة الدخل الموحدة (2025)",
                  cols(("line", "Line", "البند", T), ("line_ar", "البند (عربي)", "Line (EN)", T),
                       ("amount", "Amount", "المبلغ", M)),
                  rows, meta=dict(upto=str(AS_OF), tb_balanced=c["tb_balanced"]))


def r_consolidated_bs(s, **_):
    c = group.consolidate(s, AS_OF)
    rows = []
    for typ, lbl_en, lbl_ar, sign in (("ASSET", "Assets", "الأصول", 1), ("LIABILITY", "Liabilities", "الالتزامات", -1)):
        rows.append([f"** {lbl_en}", f"** {lbl_ar}", sign * c["sections"][typ]])
        for acc, en, ar, bal in c["detail"][typ]:
            rows.append([f"    {acc} {en}", f"    {acc} {ar}", sign * bal])
    rows.append(["** Equity (incl. current-year profit)", "** حقوق الملكية (متضمنة ربح العام)", c["total_equity"]])
    rows.append(["Non-controlling interest", "حقوق الأقلية", c["nci_total"]])
    return report("p2_consolidated_bs", "Group", "Consolidated Balance Sheet (FY2025)",
                  "المركز المالي الموحد (2025)",
                  cols(("line", "Line", "البند", T), ("line_ar", "البند (عربي)", "Line (EN)", T),
                       ("amount", "Amount", "المبلغ", M)),
                  rows, meta=dict(total_assets=c["total_assets"], total_liabilities=c["total_liabilities"],
                                  total_equity=c["total_equity"], bs_balanced=c["bs_balanced"], cta=c["cta"]))


def r_eliminations(s, **_):
    c = group.consolidate(s, AS_OF)
    rows = [[acc, *acct_names(s, acc), amt, reason] for acc, amt, reason in c["eliminations"]]
    return report("p2_eliminations", "Group", "Consolidation Eliminations", "قيود الحذف عند التوحيد",
                  cols(("account", "Account", "الحساب", T), ("en", "Name (EN)", "الاسم (إنجليزي)", T),
                       ("ar", "Name (AR)", "الاسم (عربي)", T), ("amount", "Dr(+)/Cr(-)", "مدين(+)/دائن(-)", M),
                       ("reason", "Reason", "السبب", T)),
                  rows, meta=dict(elim_balanced=c["elim_balanced"]))


def r_fx_rates(s, **_):
    rows = [[str(r.date), r.ccy, r.kind, r.rate_to_sar, r.source]
            for r in s.execute(select(p.FxRate).order_by(p.FxRate.ccy, p.FxRate.date)).scalars()]
    return report("p2_fx_rates", "Multi-Currency", "Configured FX Rates (fictional samples)",
                  "أسعار الصرف المعدة (عينات افتراضية)",
                  cols(("date", "Date", "التاريخ", T), ("ccy", "Currency", "العملة", T),
                       ("kind", "Type", "النوع", T), ("rate", "Rate vs SAR", "السعر مقابل الريال", T),
                       ("source", "Source", "المصدر", T)),
                  rows, meta=dict(note_en="Fictional configurable sample rates - not market data.",
                                  note_ar="أسعار افتراضية قابلة للتعديل وليست بيانات سوق."))


def r_fx_open_items(s, **_):
    ent_by_id = {e.id: e.code for e in group.entities(s)}
    rows = [[it.ref, ent_by_id.get(it.entity_id, "-"), it.kind, it.ccy, it.fc_amount, it.carrying_rate,
             "Settled" if it.settled else "Open", it.control_account] for it in
            s.execute(select(p.FxOpenItem)).scalars()]
    return report("p2_fx_open_items", "Multi-Currency", "Open FX Items", "البنود المفتوحة بالعملات الأجنبية",
                  cols(("ref", "Ref", "المرجع", T), ("entity", "Entity", "الكيان", T),
                       ("kind", "Kind", "النوع", T), ("ccy", "Currency", "العملة", T),
                       ("fc", "FC Amount", "المبلغ بالعملة", M), ("rate", "Carrying Rate", "سعر التقييد", T),
                       ("status", "Status", "الحالة", T), ("account", "Account", "الحساب", T)), rows)


# ---- IFRS engine ------------------------------------------------------------------------------------------------
def r_ifrs15(s, **_):
    rows = [[r["code"], r["customer"], r["price"], r["revenue"], r["billed"], r["contract_asset"],
             r["contract_liability"], r["vc_method"]] for r in ifrs.ifrs15(s, IFRS_AS_OF)]
    return report("p2_ifrs15", "IFRS", "IFRS 15 Revenue from Contracts", "معيار 15: الإيراد من العقود",
                  cols(("code", "Contract", "العقد", T), ("customer", "Customer", "العميل", T),
                       ("price", "Transaction Price", "سعر الصفقة", M), ("revenue", "Revenue to date", "الإيراد المحقق", M),
                       ("billed", "Billed", "المفوتر", M), ("asset", "Contract Asset", "أصل العقد", M),
                       ("liab", "Contract Liability", "التزام العقد", M), ("vc", "Variable Consideration", "المقابل المتغير", T)),
                  rows)


def r_ifrs16(s, **_):
    rows = [[r["code"], r["description"], "Exempt" if r["exempt"] else "Capitalised",
             r.get("initial_liability", r.get("expense_to_date")), r["liability"], r["rou_nbv"],
             r["interest"], r["depreciation"]] for r in ifrs.ifrs16(s, IFRS_AS_OF)]
    return report("p2_ifrs16", "IFRS", "IFRS 16 Leases", "معيار 16: الإيجار",
                  cols(("code", "Lease", "العقد", T), ("desc", "Description", "الوصف", T),
                       ("treat", "Treatment", "المعالجة", T), ("initial", "Initial Liab. / Expense", "التزام ابتدائي / مصروف", M),
                       ("liab", "Closing Liability", "الالتزام الختامي", M), ("rou", "ROU NBV", "صافي حق الاستخدام", M),
                       ("int", "Interest", "الفوائد", M), ("dep", "Depreciation", "الإهلاك", M)), rows)


def r_ifrs9(s, **_):
    rows = [[r["code"], r["description"], r["classification"], r["stage"], r["carrying"], r["ecl"],
             r["fair_value_gain"]] for r in ifrs.ifrs9(s, IFRS_AS_OF)]
    return report("p2_ifrs9", "IFRS", "IFRS 9 Financial Instruments", "معيار 9: الأدوات المالية",
                  cols(("code", "Instrument", "الأداة", T), ("desc", "Description", "الوصف", T),
                       ("cls", "Classification", "التصنيف", T), ("stage", "Stage", "المرحلة", T),
                       ("carrying", "Carrying Amount", "القيمة الدفترية", M), ("ecl", "ECL", "الخسائر المتوقعة", M),
                       ("fv", "FV Gain", "ربح القيمة العادلة", M)), rows)


def r_ecl(s, **_):
    e = ifrs.ecl_receivables(s, IFRS_AS_OF)
    rows = [[r["bucket"], r["exposure"], r["loss_rate"], r["ecl"]] for r in e["rows"]]
    return report("p2_ecl", "IFRS", "ECL on Trade Receivables (provision matrix)",
                  "الخسائر الائتمانية المتوقعة على المدينين",
                  cols(("bucket", "Ageing Bucket", "شريحة الأعمار", T), ("exposure", "Exposure", "التعرض", M),
                       ("rate", "Loss Rate %", "معدل الخسارة", T), ("ecl", "ECL", "الخسارة المتوقعة", M)),
                  rows, meta=dict(required=e["required"], gl_allowance=e["gl_allowance"], shortfall=e["shortfall"]))


def r_ias2(s, **_):
    r = ifrs.ias2(s, IFRS_AS_OF)
    rows = [[x["item"], x["description"], x["qty"], x["cost"], x["nrv"], x["carrying"], x["writedown"]]
            for x in r["rows"]]
    return report("p2_ias2", "IFRS", "IAS 2 Inventory NRV Test", "معيار 2: اختبار صافي قيمة المخزون",
                  cols(("item", "Item", "الصنف", T), ("desc", "Description", "الوصف", T),
                       ("qty", "Qty", "الكمية", I), ("cost", "Cost", "التكلفة", M), ("nrv", "NRV", "صافي القيمة", M),
                       ("carrying", "Carrying", "الدفترية", M), ("wd", "Write-down", "التخفيض", M)),
                  rows, meta=dict(total_writedown=r["writedown"]))


def r_ias16(s, **_):
    r = ifrs.ias16(s, IFRS_AS_OF)
    rows = [[x["category"], x["cost"], x["accumulated"], x["nbv"]] for x in r["rows"]]
    return report("p2_ias16", "IFRS", "IAS 16 Property, Plant & Equipment (cost model)",
                  "معيار 16: الممتلكات والمعدات (نموذج التكلفة)",
                  cols(("cat", "Category", "الفئة", T), ("cost", "Cost", "التكلفة", M),
                       ("acc", "Accumulated Dep.", "الإهلاك المتراكم", M), ("nbv", "NBV", "القيمة الدفترية", M)),
                  rows, meta=dict(register_nbv=r["register_nbv"], gl_nbv=r["gl_nbv"], difference=r["difference"],
                                  model="cost model only - revaluation model not implemented"))


def r_ias36(s, **_):
    rows = [[r["cgu"], r["carrying"], r["goodwill"], r["viu"], r["fvlcd"], r["recoverable"], r["impairment"],
             r["to_goodwill"], r["to_other_assets"]] for r in ifrs.ias36(s, IFRS_AS_OF)]
    return report("p2_ias36", "IFRS", "IAS 36 Impairment of Assets", "معيار 36: تدني الأصول",
                  cols(("cgu", "CGU", "الوحدة", T), ("carrying", "Carrying", "الدفترية", M),
                       ("gw", "Goodwill", "الشهرة", M), ("viu", "Value in Use", "قيمة الاستخدام", M),
                       ("fvlcd", "FV less Costs", "القيمة العادلة", M), ("rec", "Recoverable", "القابلة للاسترداد", M),
                       ("imp", "Impairment", "التدني", M), ("to_gw", "To Goodwill", "إلى الشهرة", M),
                       ("to_other", "To Other Assets", "إلى أصول أخرى", M)), rows)


def r_ias37(s, **_):
    r = ifrs.ias37(s, IFRS_AS_OF)
    rows = [[x["description"], x["category"], x["probability"], x["best_estimate"], x["present_value"],
             x["treatment"], x["carried"], x["adjustment"]] for x in r["rows"]]
    return report("p2_ias37", "IFRS", "IAS 37 Provisions & Contingencies", "معيار 37: المخصصات والالتزامات المحتملة",
                  cols(("desc", "Description", "الوصف", T), ("cat", "Category", "الفئة", T),
                       ("prob", "Probability", "الاحتمال", T), ("be", "Best Estimate", "أفضل تقدير", M),
                       ("pv", "Present Value", "القيمة الحالية", M), ("treat", "Treatment", "المعالجة", T),
                       ("carried", "Carried", "المسجل", M), ("adj", "Adjustment", "التسوية", M)),
                  rows, meta=dict(total_adjustment=r["adjustment"]))


def r_ias12(s, **_):
    r = ifrs.ias12(s, IFRS_AS_OF)
    rows = [[x["description"], x["kind"], x["carrying"], x["tax_base"], x["taxable"], x["deductible"],
             x["dtl"], x["dta"]] for x in r["rows"]]
    return report("p2_ias12", "IFRS", "IAS 12 Income Taxes", "معيار 12: ضرائب الدخل",
                  cols(("desc", "Temporary Difference", "الفرق المؤقت", T), ("kind", "Kind", "النوع", T),
                       ("carrying", "Carrying", "الدفترية", M), ("base", "Tax Base", "الأساس الضريبي", M),
                       ("taxable", "Taxable", "خاضع", M), ("deduct", "Deductible", "قابل للخصم", M),
                       ("dtl", "DTL", "التزام مؤجل", M), ("dta", "DTA", "أصل مؤجل", M)),
                  rows, meta=dict(dtl=r["dtl"], dta=r["dta"], net_deferred=r["net_deferred"],
                                  current_tax=r["current_tax"], rate_reconciliation=r["rate_reconciliation"]))


# ---- financial modeling -----------------------------------------------------------------------------------------
def r_model_projection(s, **_):
    rm = modeling.run_model(s)
    rows = [[r["year"], r["revenue"], r["ebitda"], r["ebit"], r["pbt"], r["tax"], r["net_income"],
             r["dividends"], r["capex"], r["cfo"], r["cfi"], r["cff"]] for r in rm["projection"]]
    return report("p2_model_projection", "Modeling", "Three-Statement Model Projection (5y)",
                  "إسقاط النموذج ثلاثي القوائم (5 سنوات)",
                  cols(("year", "Year", "السنة", I), ("rev", "Revenue", "الإيرادات", M),
                       ("ebitda", "EBITDA", "EBITDA", M), ("ebit", "EBIT", "EBIT", M),
                       ("pbt", "PBT", "الربح قبل الضريبة", M), ("tax", "Tax", "الضريبة", M),
                       ("ni", "Net Income", "صافي الربح", M), ("div", "Dividends", "التوزيعات", M),
                       ("capex", "Capex", "الإنفاق الرأسمالي", M), ("cfo", "CFO", "التشغيلي", M),
                       ("cfi", "CFI", "الاستثماري", M), ("cff", "CFF", "التمويلي", M)),
                  rows, meta=dict(balance_check="0 every year", wacc=rm["wacc"]["wacc"]))


def r_dcf(s, **_):
    d = modeling.run_model(s)["dcf"]
    rows = [[r["year"], r["fcff"], r["discount_factor"], r["pv"]] for r in d["rows"]]
    return report("p2_dcf", "Modeling", "DCF Valuation", "التقييم بالتدفقات المخصومة",
                  cols(("year", "Year", "السنة", I), ("fcff", "FCFF", "FCFF", M),
                       ("df", "Discount Factor", "معامل الخصم", T), ("pv", "PV", "القيمة الحالية", M)),
                  rows, meta=dict(enterprise_value=d["enterprise_value"], equity_value=d["equity_value"],
                                  terminal_value=d["terminal_value"], tv_share=d["tv_share"],
                                  wacc=d["wacc"], value_per_share=d["value_per_share"],
                                  implied_ev_ebitda=d["implied_ev_ebitda"]))


def r_sensitivity(s, **_):
    sn = modeling.sensitivity(s)
    columns = [("g", "Growth \\ WACC", "النمو \\ معدل الخصم", T)] + [
        (f"w{i}", f"{w:.1%}", f"{w:.1%}", M) for i, w in enumerate(sn["waccs"])]
    rows = [[f"{g:g}"] + list(row) for g, row in zip(sn["growths"], sn["equity"])]
    return report("p2_sensitivity", "Modeling", "Equity Value Sensitivity (WACC x growth)",
                  "حساسية قيمة حقوق الملكية",
                  cols(*columns), rows, meta=dict(ev_grid=sn["ev"]))


def r_scenarios(s, **_):
    sc = modeling.scenarios(s)
    rows = [[k, v["wacc"], v["ev"], v["equity"], v["revenue_y5"], v["ebitda_y5"], v["net_income_y5"], v["cash_y5"]]
            for k, v in sc.items()]
    return report("p2_scenarios", "Modeling", "Scenario Comparison", "مقارنة السيناريوهات",
                  cols(("scn", "Scenario", "السيناريو", T), ("wacc", "WACC", "معدل الخصم", T),
                       ("ev", "EV", "قيمة المنشأة", M), ("eq", "Equity", "حقوق الملكية", M),
                       ("rev5", "Revenue Y5", "إيرادات السنة 5", M), ("ebitda5", "EBITDA Y5", "EBITDA السنة 5", M),
                       ("ni5", "Net Income Y5", "ربح السنة 5", M), ("cash5", "Cash Y5", "نقدية السنة 5", M)), rows)


def r_monte_carlo(s, **_):
    mc = modeling.monte_carlo(s)
    rows = [[h["from_"], h["to"], h["count"]] for h in mc["histogram"]]
    return report("p2_monte_carlo", "Modeling", "Monte Carlo EV Distribution (seeded, reproducible)",
                  "توزيع مونتي كارلو لقيمة المنشأة",
                  cols(("from_", "From", "من", M), ("to", "To", "إلى", M), ("count", "Runs", "عدد المحاكاة", I)),
                  rows, meta=dict(runs=mc["runs"], seed=mc["seed"], mean_ev=mc["mean_ev"], sd_ev=mc["sd_ev"],
                                  p5=mc["p5"], p50=mc["p50"], p95=mc["p95"],
                                  prob_negative_equity=mc["prob_negative_equity"]))


def r_breakeven(s, **_):
    b = modeling.breakeven(s)
    rows = [[c["units"], c["revenue"], c["total_cost"], c["profit"]] for c in b["curve"]]
    return report("p2_breakeven", "Modeling", "Break-even Analysis", "تحليل التعادل",
                  cols(("units", "Units", "الوحدات", M), ("rev", "Revenue", "الإيرادات", M),
                       ("tc", "Total Cost", "التكلفة الكلية", M), ("profit", "Profit", "الربح", M)),
                  rows, meta=dict(cm_ratio=b["cm_ratio"], break_even_units=b["break_even_units"],
                                  break_even_revenue=b["break_even_revenue"],
                                  margin_of_safety_pct=b["margin_of_safety_pct"],
                                  degree_of_operating_leverage=b["degree_of_operating_leverage"]))


def r_capital_structure(s, **_):
    cs = modeling.capital_structure(s)
    rows = [[r["debt_ratio"], r["levered_beta"], r["cost_of_equity"], r["cost_of_debt"], r["wacc"],
             r["debt"], r["interest"], r["interest_cover"]] for r in cs["rows"]]
    return report("p2_capital_structure", "Modeling", "Capital Structure Optimization",
                  "تحسين هيكل رأس المال",
                  cols(("dr", "Debt Ratio", "نسبة الدين", T), ("beta", "Levered Beta", "بيتا", T),
                       ("ke", "Cost of Equity", "تكلفة الملكية", T), ("kd", "Cost of Debt", "تكلفة الدين", T),
                       ("wacc", "WACC", "WACC", T), ("debt", "Debt", "الدين", M),
                       ("int", "Interest", "الفوائد", M), ("cover", "Interest Cover", "تغطية الفوائد", T)),
                  rows, meta=dict(optimal_debt_ratio=cs["optimal_debt_ratio"], optimal_wacc=cs["optimal_wacc"]))


# ---- corporate finance ------------------------------------------------------------------------------------------
def r_appraisal(s, **_):
    a = corpfin.appraisal(s)
    rows = [[i, cf] for i, cf in enumerate(a["cash_flows"])]
    return report("p2_appraisal", "Corporate Finance", "Investment Appraisal", "تقييم الاستثمار",
                  cols(("year", "Year", "السنة", I), ("cf", "Cash Flow", "التدفق النقدي", M)), rows,
                  meta=dict(npv=a["npv"], irr=a["irr"], pi=a["pi"], payback=a["payback"],
                            discounted_payback=a["discounted_payback"], mirr=a["mirr"], decision=a["decision"]))


def r_capital_budgeting(s, **_):
    cb = corpfin.capital_budgeting(s)
    rows = [[r["project"], r["cost"], r["annual_cf"], r["npv"], r["irr"], r["pi"],
             "Selected" if r["selected"] else ""] for r in cb["projects"]]
    return report("p2_capital_budgeting", "Corporate Finance", "Capital Budgeting under Rationing",
                  "الموازنة الرأسمالية مع ترشيد رأس المال",
                  cols(("proj", "Project", "المشروع", T), ("cost", "Cost", "التكلفة", M),
                       ("acf", "Annual CF", "التدفق السنوي", M), ("npv", "NPV", "صافي القيمة", M),
                       ("irr", "IRR", "العائد الداخلي", T), ("pi", "PI", "مؤشر الربحية", T),
                       ("sel", "Decision", "القرار", T)),
                  rows, meta=dict(budget=cb["budget"], total_cost=cb["total_cost"], total_npv=cb["total_npv"]))


def r_loan_amortization(s, **_):
    l = corpfin.loan(s)
    rows = [[r["period"], r["opening"], r["interest"], r["principal"], r["payment"], r["closing"]]
            for r in l["rows"]]
    return report("p2_loan_amortization", "Corporate Finance", "Loan Amortization Schedule",
                  "جدول إطفاء القرض",
                  cols(("period", "Period", "الفترة", I), ("opening", "Opening", "الافتتاحي", M),
                       ("int", "Interest", "الفائدة", M), ("prin", "Principal", "الأصل", M),
                       ("pay", "Payment", "القسط", M), ("closing", "Closing", "الختامي", M)),
                  rows, meta=dict(total_interest=l["total_interest"], total_paid=l["total_paid"]))


def r_debt_capacity(s, **_):
    d = corpfin.debt_capacity(s)
    rows = [["Net debt / EBITDA limit", "حد صافي الدين إلى EBITDA", d["by_leverage"]],
            ["DSCR limit", "حد تغطية خدمة الدين", d["by_dscr"]],
            ["Interest cover limit", "حد تغطية الفوائد", d["by_icr"]],
            ["Additional capacity (binding)", "القدرة الإضافية (المقيّد)", d["additional_capacity"]]]
    return report("p2_debt_capacity", "Corporate Finance", "Debt Capacity Analysis", "تحليل القدرة على الاقتراض",
                  cols(("limit", "Constraint", "القيد", T), ("limit_ar", "القيد (عربي)", "Constraint (EN)", T),
                       ("capacity", "Capacity", "القدرة", M)), rows,
                  meta=dict(ebitda=d["ebitda"], net_debt=d["net_debt"], nd_ebitda=d["nd_ebitda"],
                            binding=d["binding"]))


def r_financing_alternatives(s, **_):
    f = corpfin.financing_alternatives(s)
    rows = [[o["option"], o["rate"], o["fee"], o["all_in_cost"], o["after_tax_cost"], o["total_interest"],
             o["total_cost"], o["first_year_payment"]] for o in f["options"]]
    return report("p2_financing_alternatives", "Corporate Finance", "Financing Alternatives",
                  "بدائل التمويل",
                  cols(("opt", "Option", "البديل", T), ("rate", "Rate", "السعر", T), ("fee", "Fee", "الرسوم", T),
                       ("allin", "All-in Cost", "التكلفة الشاملة", T), ("at", "After-tax Cost", "بعد الضريبة", T),
                       ("ti", "Total Interest", "إجمالي الفوائد", M), ("tc", "Total Cost", "التكلفة الكلية", M),
                       ("fy", "First-year Payment", "دفعة السنة الأولى", M)),
                  rows, meta=dict(need=f["need"]))


def r_dividend(s, **_):
    d = corpfin.dividend_analysis(s)
    rows = [["Net income", "صافي الربح", d["net_income"]], ["Dividend (payout)", "التوزيعات", d["dividend"]],
            ["Dividend cover", "تغطية التوزيعات", d["dividend_cover"]],
            ["ROE", "العائد على الملكية", d["roe"]], ["Sustainable growth", "النمو المستدام", d["sustainable_growth"]],
            ["Target growth", "النمو المستهدف", d["target_growth"]], ["Growth gap", "فجوة النمو", d["growth_gap"]],
            ["Withholding tax", "ضريبة الاستقطاع", d["withholding_tax"]],
            ["Cash after dividend", "النقدية بعد التوزيع", d["cash_after_dividend"]],
            ["Max dividend by cash", "أقصى توزيع ممكن نقداً", d["max_dividend_by_cash"]],
            ["Affordable", "قابل للتوزيع", "Yes" if d["affordable"] else "No"]]
    return report("p2_dividend", "Corporate Finance", "Dividend Policy Analysis", "تحليل سياسة التوزيعات",
                  cols(("item", "Item", "البند", T), ("item_ar", "البند (عربي)", "Item (EN)", T),
                       ("value", "Value", "القيمة", T)), rows)


def r_valuation(s, **_):
    v = corpfin.business_valuation(s)
    rows = [[meth["method"], meth["equity"]] for meth in v["methods"]]
    rows.append(["Blended", v["blended_equity"]])
    rows.append(["After DLOM", v["value_after_dlom"]])
    return report("p2_valuation", "Corporate Finance", "Business Valuation", "تقييم المنشأة",
                  cols(("method", "Method", "الطريقة", T), ("equity", "Equity Value", "قيمة حقوق الملكية", M)),
                  rows, meta=dict(low=v["low"], high=v["high"], marketable_value=v["marketable_value"]))


def r_restructuring(s, **_):
    r = corpfin.restructuring(s)
    rows = [["Debt before", "الدين قبل", r["debt_before"]], ["Debt after", "الدين بعد", r["debt_after"]],
            ["Equity issued", "حقوق مصدرة", r["equity_issued"]], ["Haircut", "الخصم", r["haircut"]],
            ["Fees", "الرسوم", r["fees"]], ["Debt service before", "خدمة الدين قبل", r["service_before"]],
            ["Debt service after", "خدمة الدين بعد", r["service_after"]],
            ["DSCR before", "تغطية الخدمة قبل", r["dscr_before"]], ["DSCR after", "تغطية الخدمة بعد", r["dscr_after"]],
            ["PV of saving", "القيمة الحالية للوفورات", r["pv_saving"]]]
    return report("p2_restructuring", "Corporate Finance", "Debt Restructuring Analysis",
                  "تحليل إعادة هيكلة الدين",
                  cols(("item", "Item", "البند", T), ("item_ar", "البند (عربي)", "Item (EN)", T),
                       ("value", "Value", "القيمة", T)), rows)


# ---- contracting ------------------------------------------------------------------------------------------------
def r_contract_portfolio(s, **_):
    rows = [[r["code"], r["name_en"], r["name_ar"], r["contract_value"], r["approved_vos"], r["revised_value"],
             r["cost_to_date"], r["eac"], r["pct_complete"], r["revenue_earned"], r["billed"],
             r["expected_margin"], r["expected_margin_pct"], r["onerous_loss_provision"], r["retention_held"]]
            for r in contracting.portfolio(s)]
    return report("p2_contract_portfolio", "Contracting", "Contracting Portfolio (percentage of completion)",
                  "محفظة المقاولات (نسبة الإنجاز)",
                  cols(("code", "Project", "المشروع", T), ("en", "Name (EN)", "الاسم (إنجليزي)", T),
                       ("ar", "Name (AR)", "الاسم (عربي)", T), ("cv", "Contract Value", "قيمة العقد", M),
                       ("vos", "Approved VOs", "الأوامر التغييرية", M), ("rv", "Revised Value", "القيمة المعدلة", M),
                       ("ctd", "Cost to Date", "التكلفة حتى تاريخه", M), ("eac", "EAC", "التكلفة عند الإتمام", M),
                       ("pct", "% Complete", "نسبة الإنجاز", T), ("rev", "Revenue Earned", "الإيراد المحقق", M),
                       ("billed", "Billed", "المفوتر", M), ("em", "Expected Margin", "الهامش المتوقع", M),
                       ("emp", "Margin %", "نسبة الهامش", T), ("olp", "Onerous Provision", "مخصص العقود الخاسرة", M),
                       ("ret", "Retention", "المستقطعات", M)), rows)


def r_project_ipc(s, project=None, **_):
    code = project or contracting.portfolio(s)[0]["code"]
    sched = contracting.ipc_schedule(s, code)
    rows = [[r["no"], str(r["date"]), r["this_period"], r["retention"], r["advance_recovery"],
             r["vat"], r["net_payable"], r["cumulative"], r["status"]] for r in sched["rows"]]
    return report("p2_project_ipc", "Contracting", f"IPC Schedule - {code}", f"جدول المستخلصات - {code}",
                  cols(("no", "IPC #", "رقم المستخلص", I), ("date", "Date", "التاريخ", T),
                       ("gross", "This Period", "هذه الفترة", M), ("ret", "Retention", "المستقطع", M),
                       ("adv", "Advance Recovery", "استرداد الدفعة المقدمة", M), ("vat", "VAT", "الضريبة", M),
                       ("net", "Net Payable", "الصافي المستحق", M), ("cum", "Cumulative", "التراكمي", M),
                       ("status", "Status", "الحالة", T)),
                  rows, meta=dict(project=code, total_gross=sched["total_gross"],
                                  total_retention=sched["total_retention"], total_net=sched["total_net"]))


def r_project_cashflow(s, project=None, **_):
    code = project or contracting.portfolio(s)[0]["code"]
    cf = contracting.project_cashflow(s, code)
    rows = [[str(r["month"]), r["billing"], r["cost"], r["receipts"], r["payments"], r["net"], r["cumulative"]]
            for r in cf["rows"]]
    return report("p2_project_cashflow", "Contracting", f"Project Cash-flow & Funding - {code}",
                  f"التدفق النقدي والتمويل - {code}",
                  cols(("month", "Month", "الشهر", T), ("billing", "Billing", "الفوترة", M),
                       ("cost", "Cost", "التكلفة", M), ("in", "Receipts", "المقبوضات", M),
                       ("out", "Payments", "المدفوعات", M), ("net", "Net", "الصافي", M),
                       ("cum", "Cumulative", "التراكمي", M)),
                  rows, meta=dict(project=code, peak_funding=cf["peak_funding"],
                                  retention_to_collect=cf["retention_to_collect"]))


# ---- catering / Hajj --------------------------------------------------------------------------------------------
def r_catering_contracts(s, **_):
    rows = [[r["code"], r["name_en"], r["name_ar"], r["season"], r["meals"], r["pilgrims"], r["revenue"],
             r["total_cost"], r["cost_per_meal"], r["food_cost_pct"], r["waste_pct"], r["margin"], r["margin_pct"]]
            for r in catering.contract_economics(s)]
    return report("p2_catering_contracts", "Catering", "Catering & Hajj Contract Economics",
                  "اقتصاديات عقود الإعاشة والحج",
                  cols(("code", "Contract", "العقد", T), ("en", "Name (EN)", "الاسم (إنجليزي)", T),
                       ("ar", "Name (AR)", "الاسم (عربي)", T), ("season", "Season", "الموسم", T),
                       ("meals", "Meals", "الوجبات", I), ("pilgrims", "Pilgrims", "الحجاج", I),
                       ("rev", "Revenue", "الإيرادات", M), ("tc", "Total Cost", "التكلفة الكلية", M),
                       ("cpm", "Cost / Meal", "تكلفة الوجبة", M), ("fcp", "Food Cost %", "نسبة تكلفة الطعام", T),
                       ("waste", "Waste %", "نسبة الهدر", T), ("margin", "Margin", "الهامش", M),
                       ("mp", "Margin %", "نسبة الهامش", T)), rows)


def r_catering_seasonal(s, **_):
    rows = [[r["season"], r["revenue"], r["cost"], r["margin"], r["margin_pct"], r["meals"], r["pilgrims"],
             r["cost_per_meal"]] for r in catering.seasonal(s)]
    return report("p2_catering_seasonal", "Catering", "Seasonal Analysis (Ramadan / Hajj / Off-season)",
                  "التحليل الموسمي (رمضان / الحج / خارج الموسم)",
                  cols(("season", "Season", "الموسم", T), ("rev", "Revenue", "الإيرادات", M),
                       ("cost", "Cost", "التكلفة", M), ("margin", "Margin", "الهامش", M),
                       ("mp", "Margin %", "نسبة الهامش", T), ("meals", "Meals", "الوجبات", I),
                       ("pilgrims", "Pilgrims", "الحجاج", I), ("cpm", "Cost / Meal", "تكلفة الوجبة", M)), rows)


# ---- treasury ---------------------------------------------------------------------------------------------------
def r_liquidity(s, **_):
    l = treasury.daily_liquidity(s)
    rows = [[str(r["date"]), r["net_movement"], r["closing"]] for r in l["rows"]]
    return report("p2_liquidity", "Treasury", "Daily Liquidity (December 2025)", "السيولة اليومية (ديسمبر 2025)",
                  cols(("date", "Date", "التاريخ", T), ("net", "Net Movement", "صافي الحركة", M),
                       ("closing", "Closing", "الختامي", M)), rows,
                  meta=dict(opening=l["opening"], min=l["min"], max=l["max"], closing=l["closing"]))


def r_facilities(s, **_):
    f = treasury.facilities(s)
    rows = [[r["bank"], r["kind"], r["limit"], r["drawn"], r["available"], r["utilisation"], r["rate_pct"],
             str(r["maturity"]), r["days_to_maturity"]] for r in f["rows"]]
    return report("p2_facilities", "Treasury", "Bank Facilities", "التسهيلات البنكية",
                  cols(("bank", "Bank", "البنك", T), ("kind", "Kind", "النوع", T), ("limit", "Limit", "الحد", M),
                       ("drawn", "Drawn", "المسحوب", M), ("avail", "Available", "المتاح", M),
                       ("util", "Utilisation %", "نسبة الاستخدام", T), ("rate", "Rate %", "السعر", T),
                       ("mat", "Maturity", "الاستحقاق", T), ("days", "Days to Maturity", "الأيام للاستحقاق", I)),
                  rows, meta=dict(total_limit=f["total_limit"], total_drawn=f["total_drawn"],
                                  utilisation=f["utilisation"], headroom=f["headroom"]))


def r_debt_maturity(s, **_):
    d = treasury.debt_maturity(s)
    rows = [[r["year"], r["amount"], r["pct_of_total"], r["cumulative_pct"]] for r in d["rows"]]
    return report("p2_debt_maturity", "Treasury", "Debt Maturity Profile", "الملف الزمني لاستحقاق الدين",
                  cols(("year", "Year", "السنة", I), ("amount", "Amount", "المبلغ", M),
                       ("pct", "% of Total", "من الإجمالي", T), ("cum", "Cumulative %", "التراكمي", T)),
                  rows, meta=dict(total=d["total"]))


def r_covenants(s, **_):
    c = treasury.covenants(s)
    rows = [[r["bank"], r["metric"], r["op"], r["threshold"], r["actual"], r["headroom"], r["status"]]
            for r in c["rows"]]
    return report("p2_covenants", "Treasury", "Covenant Compliance", "الالتزام بالتعهدات البنكية",
                  cols(("bank", "Bank", "البنك", T), ("metric", "Metric", "المؤشر", T), ("op", "Op", "الشرط", T),
                       ("thr", "Threshold", "الحد", T), ("act", "Actual", "الفعلي", T),
                       ("head", "Headroom", "الهامش", T), ("status", "Status", "الحالة", T)), rows)


def r_stress(s, **_):
    st = treasury.stress_test(s)
    rows = [[r["week"], r["base_closing"], r["stress_receipts"], r["stress_payments"], r["stress_closing"]]
            for r in st["rows"]]
    return report("p2_stress", "Treasury", "13-week Liquidity Stress Test", "اختبار ضغط السيولة (13 أسبوعاً)",
                  cols(("week", "Week", "الأسبوع", I), ("base", "Base Closing", "الأساسي", M),
                       ("sr", "Stress Receipts", "المقبوضات (ضغط)", M), ("sp", "Stress Payments", "المدفوعات (ضغط)", M),
                       ("sc", "Stress Closing", "الختامي (ضغط)", M)), rows,
                  meta=dict(base_min=st["base_min"], stress_min=st["stress_min"],
                            stress_min_week=st["stress_min_week"], policy_floor=st["policy_floor"],
                            shortfall_vs_policy=st["shortfall_vs_policy"]))


def r_alerts(s, **_):
    rows = [[a["level"], a["area"], a["message_en"], a["message_ar"]] for a in treasury.alerts(s)]
    return report("p2_alerts", "Treasury", "Treasury Alerts", "تنبيهات الخزينة",
                  cols(("level", "Level", "المستوى", T), ("area", "Area", "المجال", T),
                       ("en", "Message (EN)", "الرسالة (إنجليزي)", T), ("ar", "Message (AR)", "الرسالة (عربي)", T)),
                  rows)


# ---- compliance -------------------------------------------------------------------------------------------------
def r_einvoice_readiness(s, **_):
    r = compliance.einvoice_readiness(s)
    rows = [[x["number"], str(x["issue_date"]), x["total"], len(x["xml_issues"]), len(x["qr_issues"]),
             x["status"], x["submission"]] for x in r["rows"]]
    return report("p2_einvoice_readiness", "Compliance", "E-invoicing Readiness (local validation only)",
                  "جاهزية الفوترة الإلكترونية (تحقق محلي فقط)",
                  cols(("num", "Invoice", "الفاتورة", T), ("date", "Date", "التاريخ", T),
                       ("total", "Total", "الإجمالي", M), ("xml", "XML Issues", "ملاحظات XML", I),
                       ("qr", "QR Issues", "ملاحظات QR", I), ("status", "Status", "الحالة", T),
                       ("sub", "Submission", "الإرسال", T)), rows,
                  meta=dict(passed=r["passed"], total=r["total"], score=r["score"], disclaimer=r["disclaimer"]))


def r_vat_reconciliation(s, **_):
    r = compliance.vat_reconciliation(s)
    rows = [[x["item"], x["subledger"], x["gl"], x["difference"]] for x in r["rows"]]
    return report("p2_vat_reconciliation", "Compliance", "VAT Reconciliation (subledger vs GL)",
                  "مطابقة ضريبة القيمة المضافة",
                  cols(("item", "Item", "البند", T), ("sub", "Subledger", "الدفاتر الفرعية", M),
                       ("gl", "GL", "الأستاذ العام", M), ("diff", "Difference", "الفرق", M)),
                  rows, meta=dict(note=r["note"]))


def r_wht(s, **_):
    w = compliance.wht_summary(s)
    rows = [[r["type"], r["gross"], r["withheld"], r["expected"], r["rate"], r["difference"]] for r in w["rows"]]
    return report("p2_wht", "Compliance", "Withholding Tax Summary", "ملخص ضريبة الاستقطاع",
                  cols(("type", "Payment Type", "نوع الدفعة", T), ("gross", "Gross", "الإجمالي", M),
                       ("wh", "Withheld", "المستقطع", M), ("exp", "Expected", "المتوقع", M),
                       ("rate", "Rate", "النسبة", T), ("diff", "Difference", "الفرق", M)),
                  rows, meta=dict(total_gross=w["total_gross"], total_withheld=w["total_withheld"],
                                  total_difference=w["total_difference"]))


def r_zakat_wp(s, **_):
    z = compliance.zakat_working_paper(s)
    rows = [["Zakat base", "الوعاء الزكوي", z["zakat_base"]],
            ["Adjusted profit", "الربح المعدل", z["adjusted_profit"]],
            ["Charged on", "أساس الاحتساب", z["charged_on"]],
            ["Zakat due", "الزكاة المستحقة", z["zakat_due"]],
            ["Zakat expense in GL", "مصروف الزكاة بالأستاذ", z["zakat_expense_in_gl"]],
            ["Difference", "الفرق", z["difference"]]]
    return report("p2_zakat_wp", "Compliance", "Zakat Working Paper (group basis)",
                  "ورقة عمل الزكاة (أساس المجموعة)",
                  cols(("item", "Item", "البند", T), ("item_ar", "البند (عربي)", "Item (EN)", T),
                       ("value", "Value", "القيمة", T)), rows, meta=dict(note=z["note"], rate=z["rate"]))


# ---- security / governance --------------------------------------------------------------------------------------
def r_sod_matrix(s, **_):
    rows = [[r["role"], ", ".join(r["conflicts"]) or "None", r["count"], r["mitigation"]]
            for r in security2.sod_role_matrix()]
    return report("p2_sod_matrix", "Security", "Segregation of Duties Matrix", "مصفوفة الفصل بين المهام",
                  cols(("role", "Role", "الدور", T), ("conflicts", "Conflicts", "التعارضات", T),
                       ("count", "Count", "العدد", I), ("mitigation", "Mitigation", "المعالجة", T)),
                  rows)


def r_sod_violations(s, **_):
    rows = [[r["ref"], r["created_by"], r["approved_by"], r["posted_by"]]
            for r in security2.sod_transaction_violations(s)]
    return report("p2_sod_violations", "Security", "SoD Transaction Violations", "مخالفات الفصل بين المهام",
                  cols(("ref", "Entry", "القيد", T), ("created", "Created By", "أنشأه", T),
                       ("approved", "Approved By", "اعتمده", T), ("posted", "Posted By", "رحّله", T)), rows)


def r_login_attempts(s, **_):
    rows = [[str(a.at), a.username, "Success" if a.success else "Failed"]
            for a in s.execute(select(p.LoginAttempt).order_by(p.LoginAttempt.at.desc()).limit(200)).scalars()]
    return report("p2_login_attempts", "Security", "Login Attempts", "محاولات الدخول",
                  cols(("ts", "Time", "الوقت", T), ("user", "User", "المستخدم", T),
                       ("result", "Result", "النتيجة", T)), rows)


def r_active_sessions(s, **_):
    rows = [[a.username, a.jti[:8] + "...", str(a.created_at), str(a.last_seen), "Revoked" if a.revoked else "Active"]
            for a in s.execute(select(p.AuthSession).order_by(p.AuthSession.last_seen.desc())).scalars()]
    return report("p2_active_sessions", "Security", "User Sessions", "جلسات المستخدمين",
                  cols(("user", "User", "المستخدم", T), ("jti", "Session", "الجلسة", T),
                       ("created", "Created", "أنشئت", T), ("seen", "Last Seen", "آخر نشاط", T),
                       ("status", "Status", "الحالة", T)), rows)


REGISTRY = {
    "p2_entities": ("Group", "Group Entities", "كيانات المجموعة", r_entities),
    "p2_entity_tb": ("Group", "Entity Trial Balance", "ميزان مراجعة الكيان", r_entity_tb),
    "p2_ic_reconciliation": ("Group", "Intercompany Reconciliation", "مطابقة الحسابات البينية", r_ic_reconciliation),
    "p2_consolidated_is": ("Group", "Consolidated Income Statement", "قائمة الدخل الموحدة", r_consolidated_is),
    "p2_consolidated_bs": ("Group", "Consolidated Balance Sheet", "المركز المالي الموحد", r_consolidated_bs),
    "p2_eliminations": ("Group", "Consolidation Eliminations", "قيود الحذف", r_eliminations),
    "p2_fx_rates": ("Multi-Currency", "FX Rates", "أسعار الصرف", r_fx_rates),
    "p2_fx_open_items": ("Multi-Currency", "Open FX Items", "البنود المفتوحة بالعملات", r_fx_open_items),
    "p2_ifrs15": ("IFRS", "IFRS 15 Revenue", "معيار 15", r_ifrs15),
    "p2_ifrs16": ("IFRS", "IFRS 16 Leases", "معيار 16", r_ifrs16),
    "p2_ifrs9": ("IFRS", "IFRS 9 Instruments", "معيار 9", r_ifrs9),
    "p2_ecl": ("IFRS", "ECL Matrix", "الخسائر الائتمانية", r_ecl),
    "p2_ias2": ("IFRS", "IAS 2 NRV", "معيار 2", r_ias2),
    "p2_ias16": ("IFRS", "IAS 16 PP&E", "معيار 16 (أصول)", r_ias16),
    "p2_ias36": ("IFRS", "IAS 36 Impairment", "معيار 36", r_ias36),
    "p2_ias37": ("IFRS", "IAS 37 Provisions", "معيار 37", r_ias37),
    "p2_ias12": ("IFRS", "IAS 12 Income Taxes", "معيار 12", r_ias12),
    "p2_model_projection": ("Modeling", "3-Statement Projection", "إسقاط ثلاثي القوائم", r_model_projection),
    "p2_dcf": ("Modeling", "DCF Valuation", "التقييم بالتدفقات", r_dcf),
    "p2_sensitivity": ("Modeling", "Sensitivity", "الحساسية", r_sensitivity),
    "p2_scenarios": ("Modeling", "Scenarios", "السيناريوهات", r_scenarios),
    "p2_monte_carlo": ("Modeling", "Monte Carlo", "مونتي كارلو", r_monte_carlo),
    "p2_breakeven": ("Modeling", "Break-even", "التعادل", r_breakeven),
    "p2_capital_structure": ("Modeling", "Capital Structure", "هيكل رأس المال", r_capital_structure),
    "p2_appraisal": ("Corporate Finance", "Investment Appraisal", "تقييم الاستثمار", r_appraisal),
    "p2_capital_budgeting": ("Corporate Finance", "Capital Budgeting", "الموازنة الرأسمالية", r_capital_budgeting),
    "p2_loan_amortization": ("Corporate Finance", "Loan Amortization", "إطفاء القرض", r_loan_amortization),
    "p2_debt_capacity": ("Corporate Finance", "Debt Capacity", "القدرة على الاقتراض", r_debt_capacity),
    "p2_financing_alternatives": ("Corporate Finance", "Financing Alternatives", "بدائل التمويل", r_financing_alternatives),
    "p2_dividend": ("Corporate Finance", "Dividend Analysis", "تحليل التوزيعات", r_dividend),
    "p2_valuation": ("Corporate Finance", "Business Valuation", "تقييم المنشأة", r_valuation),
    "p2_restructuring": ("Corporate Finance", "Debt Restructuring", "إعادة هيكلة الدين", r_restructuring),
    "p2_contract_portfolio": ("Contracting", "Contract Portfolio", "محفظة المقاولات", r_contract_portfolio),
    "p2_project_ipc": ("Contracting", "IPC Schedule", "جدول المستخلصات", r_project_ipc),
    "p2_project_cashflow": ("Contracting", "Project Cash-flow", "التدفق النقدي للمشروع", r_project_cashflow),
    "p2_catering_contracts": ("Catering", "Catering Contracts", "عقود الإعاشة", r_catering_contracts),
    "p2_catering_seasonal": ("Catering", "Seasonal Analysis", "التحليل الموسمي", r_catering_seasonal),
    "p2_liquidity": ("Treasury", "Daily Liquidity", "السيولة اليومية", r_liquidity),
    "p2_facilities": ("Treasury", "Bank Facilities", "التسهيلات البنكية", r_facilities),
    "p2_debt_maturity": ("Treasury", "Debt Maturity", "استحقاق الدين", r_debt_maturity),
    "p2_covenants": ("Treasury", "Covenants", "التعهدات", r_covenants),
    "p2_stress": ("Treasury", "Stress Test", "اختبار الضغط", r_stress),
    "p2_alerts": ("Treasury", "Treasury Alerts", "تنبيهات الخزينة", r_alerts),
    "p2_einvoice_readiness": ("Compliance", "E-invoicing Readiness", "جاهزية الفوترة", r_einvoice_readiness),
    "p2_vat_reconciliation": ("Compliance", "VAT Reconciliation", "مطابقة الضريبة", r_vat_reconciliation),
    "p2_wht": ("Compliance", "WHT Summary", "ضريبة الاستقطاع", r_wht),
    "p2_zakat_wp": ("Compliance", "Zakat Working Paper", "ورقة عمل الزكاة", r_zakat_wp),
    "p2_sod_matrix": ("Security", "SoD Matrix", "مصفوفة الفصل", r_sod_matrix),
    "p2_sod_violations": ("Security", "SoD Violations", "مخالفات الفصل", r_sod_violations),
    "p2_login_attempts": ("Security", "Login Attempts", "محاولات الدخول", r_login_attempts),
    "p2_active_sessions": ("Security", "User Sessions", "جلسات المستخدمين", r_active_sessions),
}

TITLES = {k: (g, en, ar) for k, (g, en, ar, _) in REGISTRY.items()}


def run_report(session, key: str, **params):
    grp, en, ar, fn = REGISTRY[key]
    return fn(session, **params)
