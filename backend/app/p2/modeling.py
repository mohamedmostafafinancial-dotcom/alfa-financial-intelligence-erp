"""Financial Modeling Center: integrated three-statement model, DCF, WACC, NPV/IRR, sensitivity,
scenarios, Monte Carlo, break-even and capital-structure analysis.

Every output is computed from (a) FY2025 actuals read from the posted ledger and (b) editable
assumptions stored in p2_model_assumptions. Nothing is a pasted result."""
import math
import random
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from . import models as p
from ..ledger import balances_by_account
from .core import D, ZERO, PL_TYPES

YEARS = 5

DEFAULTS = {
    "three_statement": {
        "revenue_growth": (0.10, "Revenue growth p.a.", "نمو الإيرادات سنوياً"),
        "revenue_growth_step": (-0.005, "Annual change in growth", "التغير السنوي في النمو"),
        "cogs_pct": (None, "Cost of revenue % of revenue", "تكلفة الإيراد % من الإيراد"),
        "opex_pct": (None, "Operating expenses % of revenue (excl. depreciation)", "المصاريف التشغيلية %"),
        "dep_rate": (0.12, "Depreciation % of opening net PPE", "الإهلاك % من الأصول الثابتة"),
        "capex_pct": (0.03, "Capex % of revenue", "الإنفاق الرأسمالي %"),
        "dso": (None, "Receivable days", "أيام التحصيل"),
        "dio": (None, "Inventory days", "أيام المخزون"),
        "dpo": (None, "Payable days", "أيام السداد"),
        "interest_rate": (0.065, "Interest rate on debt", "معدل الفائدة على الدين"),
        "cash_rate": (0.03, "Interest rate on cash", "معدل العائد على النقد"),
        "tax_rate": (0.05, "Effective tax/zakat rate on profit before tax", "معدل الزكاة/الضريبة الفعلي"),
        "payout": (0.30, "Dividend payout ratio", "نسبة التوزيعات"),
        "debt_repayment": (500000.0, "Scheduled debt repayment p.a. (SAR)", "سداد الدين السنوي"),
    },
    "wacc": {
        "rf": (0.052, "Risk-free rate (SAR sukuk proxy)", "العائد الخالي من المخاطر"),
        "erp": (0.060, "Equity risk premium", "علاوة مخاطر السوق"),
        "beta_u": (0.85, "Unlevered beta", "بيتا غير مرفوعة"),
        "size_premium": (0.020, "Size / specific premium", "علاوة الحجم"),
        "kd": (0.070, "Pre-tax cost of debt", "تكلفة الدين قبل الضريبة"),
        "tax": (0.05, "Tax rate on interest shield", "معدل الضريبة"),
        "debt_weight": (0.30, "Target debt / (debt+equity)", "وزن الدين المستهدف"),
    },
    "dcf": {
        "terminal_growth": (0.025, "Terminal growth g", "نمو القيمة النهائية"),
        "exit_multiple": (7.0, "Exit EV/EBITDA multiple", "مضاعف الخروج"),
        "use_exit_multiple": (0.0, "1 = exit multiple, 0 = Gordon growth", "1 = مضاعف"),
        "mid_year": (1.0, "1 = mid-year discounting", "خصم منتصف السنة"),
        "shares": (1_000_000.0, "Shares / units outstanding", "عدد الحصص"),
    },
    "scn_down": {"growth_delta": (-0.05, "Growth delta", "فرق النمو"), "margin_delta": (-0.02, "EBITDA margin delta", "فرق الهامش"),
                 "wacc_delta": (0.015, "WACC delta", "فرق WACC")},
    "scn_up": {"growth_delta": (0.04, "Growth delta", "فرق النمو"), "margin_delta": (0.015, "EBITDA margin delta", "فرق الهامش"),
               "wacc_delta": (-0.01, "WACC delta", "فرق WACC")},
    "montecarlo": {
        "runs": (2000.0, "Simulation runs", "عدد التجارب"), "seed": (2026.0, "Random seed", "بذرة عشوائية"),
        "growth_sd": (0.04, "Std dev of growth", "انحراف النمو"), "margin_sd": (0.015, "Std dev of EBITDA margin", "انحراف الهامش"),
        "wacc_sd": (0.008, "Std dev of WACC", "انحراف WACC"), "g_min": (0.015, "Terminal g min", "أدنى نمو نهائي"),
        "g_max": (0.035, "Terminal g max", "أعلى نمو نهائي"),
    },
    "breakeven": {
        "price": (25.0, "Selling price per meal", "سعر الوجبة"), "variable_cost": (15.5, "Variable cost per meal", "التكلفة المتغيرة"),
        "fixed_costs": (4_200_000.0, "Fixed costs per year", "التكاليف الثابتة"), "target_profit": (1_000_000.0, "Target profit", "الربح المستهدف"),
        "actual_units": (650_000.0, "Actual units sold", "الوحدات الفعلية"),
    },
    "capstructure": {
        "ebit": (None, "EBIT used for coverage", "الأرباح التشغيلية"), "total_capital": (None, "Total capital (SAR)", "رأس المال الكلي"),
        "kd_base": (0.060, "Base cost of debt at low leverage", "تكلفة الدين الأساسية"),
        "kd_slope": (0.080, "Added cost of debt per unit of D/V squared", "ميل تكلفة الدين"),
    },
}


def assumptions(session, model):
    """{key: value} with defaults filled from DEFAULTS (None defaults are derived from actuals)."""
    out = {k: v[0] for k, v in DEFAULTS.get(model, {}).items()}
    for r in session.execute(select(p.ModelAssumption).where(p.ModelAssumption.model == model)).scalars():
        out[r.key] = r.value
    return out


def set_assumptions(session, model, values: dict):
    if model not in DEFAULTS:
        raise ValueError("Unknown model")
    for k, v in values.items():
        if k not in DEFAULTS[model]:
            raise ValueError(f"Unknown assumption {k}")
        row = session.execute(select(p.ModelAssumption).where(p.ModelAssumption.model == model,
                                                              p.ModelAssumption.key == k)).scalars().first()
        if row:
            row.value = float(v)
        else:
            d = DEFAULTS[model][k]
            session.add(p.ModelAssumption(model=model, key=k, value=float(v), label_en=d[1], label_ar=d[2]))
    session.flush()


def seed_assumption_rows(session):
    for model, d in DEFAULTS.items():
        for k, (v, en, ar) in d.items():
            if v is not None:
                session.add(p.ModelAssumption(model=model, key=k, value=float(v), label_en=en, label_ar=ar))


# ---- actuals -------------------------------------------------------------------------------------------
def actuals(session, year=2025):
    """FY actuals and closing balance sheet groups from the posted ledger (SAR)."""
    up = date(year, 12, 31)
    pl = balances_by_account(session, upto=up, since=date(year, 1, 1), side="c")
    def s(types=None, subs=None, codes=None):
        t = ZERO
        for c, (_, _, typ, sub, bal) in pl.items():
            if (types and typ in types) or (subs and sub in subs) or (codes and c in codes):
                t += bal
        return t
    revenue = s(types=["REVENUE"])
    cogs = -s(types=["COST_OF_REVENUE"])
    dep = -s(subs=["depreciation"])
    opex = -s(types=["OPEX"]) - dep
    other_inc = s(types=["OTHER_INCOME"])
    fin = -s(types=["FINANCE_COST"])
    tax = -s(types=["ZAKAT_TAX"])
    bs = balances_by_account(session, upto=up)  # signed Dr-Cr, CLOSING excluded => P&L open, 3201 pre-close
    g = {"cash": ZERO, "ar": ZERO, "inv": ZERO, "oca": ZERO, "ppe": ZERO, "onca": ZERO, "ap": ZERO, "debt": ZERO, "ol": ZERO}
    for c, (_, _, typ, sub, bal) in bs.items():
        if typ == "ASSET" and sub == "vat_input":
            g["ol"] -= bal      # VAT input netted against VAT output, as in the Phase 1 balance sheet
        elif typ == "ASSET":
            k = {"cash": "cash", "ar": "ar", "inventory": "inv", "prepaid": "oca", "other_current": "oca",
                 "ppe_cost": "ppe", "ppe_accum": "ppe", "wip": "ppe"}.get(sub, "onca")
            g[k] += bal
        elif typ == "LIABILITY":
            k = "ap" if sub == "ap" else ("debt" if sub == "loan" else "ol")
            g[k] += -bal
    assets = sum((g[k] for k in ("cash", "ar", "inv", "oca", "ppe", "onca")), ZERO)
    liab = g["ap"] + g["debt"] + g["ol"]
    ebitda = revenue - cogs - opex
    return dict(year=year, revenue=revenue, cogs=cogs, opex=opex, dep=dep, ebitda=ebitda, other_income=other_inc,
                finance=fin, tax=tax, net_income=revenue - cogs - opex - dep + other_inc - fin - tax, bs=g,
                equity=assets - liab, assets=assets, liabilities=liab)


def derived_assumptions(session, model="three_statement"):
    a = assumptions(session, model)
    ac = actuals(session)
    rev, cogs = float(ac["revenue"]), float(ac["cogs"])
    if a.get("cogs_pct") is None:
        a["cogs_pct"] = cogs / rev
    if a.get("opex_pct") is None:
        a["opex_pct"] = float(ac["opex"]) / rev
    if a.get("dso") is None:
        a["dso"] = float(ac["bs"]["ar"]) / rev * 365
    if a.get("dio") is None:
        a["dio"] = float(ac["bs"]["inv"]) / cogs * 365
    if a.get("dpo") is None:
        a["dpo"] = float(ac["bs"]["ap"]) / cogs * 365
    return a, ac


# ---- three-statement ---------------------------------------------------------------------------------------
def three_statement(a: dict, ac: dict, years=YEARS):
    f = float
    bs0 = {k: f(v) for k, v in ac["bs"].items()}
    prev = dict(cash=bs0["cash"], ar=bs0["ar"], inv=bs0["inv"], oca=bs0["oca"], ppe=bs0["ppe"], onca=bs0["onca"],
                ap=bs0["ap"], debt=bs0["debt"], ol=bs0["ol"], equity=f(ac["equity"]))
    rev_prev = f(ac["revenue"])
    out = []
    g = a["revenue_growth"]
    for t in range(1, years + 1):
        rev = rev_prev * (1 + g)
        cogs = rev * a["cogs_pct"]
        opex = rev * a["opex_pct"]
        ebitda = rev - cogs - opex
        dep = prev["ppe"] * a["dep_rate"]
        ebit = ebitda - dep
        interest = prev["debt"] * a["interest_rate"]
        int_inc = prev["cash"] * a["cash_rate"]
        pbt = ebit - interest + int_inc
        tax = max(0.0, pbt) * a["tax_rate"]
        ni = pbt - tax
        div = max(0.0, ni) * a["payout"]
        ar = rev * a["dso"] / 365
        inv = cogs * a["dio"] / 365
        ap = cogs * a["dpo"] / 365
        capex = rev * a["capex_pct"]
        repay = min(prev["debt"], a["debt_repayment"])
        d_nwc = (ar - prev["ar"]) + (inv - prev["inv"]) - (ap - prev["ap"])
        cfo = ni + dep - d_nwc
        cfi = -capex
        cff = -repay - div
        cash = prev["cash"] + cfo + cfi + cff
        cur = dict(cash=cash, ar=ar, inv=inv, oca=prev["oca"], ppe=prev["ppe"] + capex - dep, onca=prev["onca"],
                   ap=ap, debt=prev["debt"] - repay, ol=prev["ol"], equity=prev["equity"] + ni - div)
        assets = sum(cur[k] for k in ("cash", "ar", "inv", "oca", "ppe", "onca"))
        liab_eq = cur["ap"] + cur["debt"] + cur["ol"] + cur["equity"]
        out.append(dict(year=2025 + t, revenue=rev, cogs=cogs, opex=opex, ebitda=ebitda, dep=dep, ebit=ebit,
                        interest=interest, interest_income=int_inc, pbt=pbt, tax=tax, net_income=ni, dividends=div,
                        capex=capex, d_nwc=d_nwc, cfo=cfo, cfi=cfi, cff=cff, net_cash_flow=cfo + cfi + cff,
                        bs=cur, total_assets=assets, total_liab_equity=liab_eq, balance_check=assets - liab_eq,
                        fcff=ebit * (1 - a["tax_rate"]) + dep - capex - d_nwc))
        prev = cur
        rev_prev = rev
        g = g + a["revenue_growth_step"]
    return out


# ---- WACC / NPV / IRR -------------------------------------------------------------------------------------------
def wacc_calc(w: dict):
    dw = w["debt_weight"]
    ew = 1 - dw
    beta_l = w["beta_u"] * (1 + (1 - w["tax"]) * dw / ew) if ew else w["beta_u"]
    ke = w["rf"] + beta_l * w["erp"] + w["size_premium"]
    kd_at = w["kd"] * (1 - w["tax"])
    return dict(beta_levered=beta_l, cost_of_equity=ke, cost_of_debt_after_tax=kd_at, equity_weight=ew,
                debt_weight=dw, wacc=ew * ke + dw * kd_at)


def npv(rate, cfs):
    return sum(cf / (1 + rate) ** t for t, cf in enumerate(cfs))


def irr(cfs):
    """IRR by bisection on [-0.99, 10]; returns None when no sign change (no IRR)."""
    f = lambda r: npv(r, cfs)
    lo, hi = -0.99, 10.0
    if f(lo) * f(hi) > 0:
        return None
    for _ in range(300):
        mid = (lo + hi) / 2
        if f(lo) * f(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


# ---- DCF ------------------------------------------------------------------------------------------------------------
def dcf(proj, a_dcf, wacc, net_debt):
    n = len(proj)
    mid = a_dcf["mid_year"] >= 0.5
    pv = 0.0
    rows = []
    for i, y in enumerate(proj, 1):
        t = i - 0.5 if mid else i
        df = 1 / (1 + wacc) ** t
        pv += y["fcff"] * df
        rows.append(dict(year=y["year"], fcff=y["fcff"], discount_factor=df, pv=y["fcff"] * df))
    last = proj[-1]
    if a_dcf["use_exit_multiple"] >= 0.5:
        tv = last["ebitda"] * a_dcf["exit_multiple"]
        pv_tv = tv / (1 + wacc) ** n
    else:
        g = a_dcf["terminal_growth"]
        if wacc <= g:
            raise ValueError("WACC must exceed terminal growth")
        tv = last["fcff"] * (1 + g) / (wacc - g)
        pv_tv = tv / (1 + wacc) ** (n - 0.5 if mid else n)
    ev = pv + pv_tv
    eq = ev - net_debt
    return dict(rows=rows, pv_fcff=pv, terminal_value=tv, pv_terminal_value=pv_tv, enterprise_value=ev,
                net_debt=net_debt, equity_value=eq, tv_share=pv_tv / ev if ev else 0, wacc=wacc,
                value_per_share=eq / a_dcf["shares"] if a_dcf.get("shares") else None,
                implied_ev_ebitda=ev / proj[0]["ebitda"] if proj[0]["ebitda"] else None)


def run_model(session, overrides=None):
    a, ac = derived_assumptions(session)
    w, d = assumptions(session, "wacc"), assumptions(session, "dcf")
    overrides = overrides or {}
    a = dict(a)
    a["revenue_growth"] += overrides.get("growth_delta", 0.0)
    a["opex_pct"] -= overrides.get("margin_delta", 0.0)
    wc = wacc_calc(w)
    wacc = wc["wacc"] + overrides.get("wacc_delta", 0.0)
    proj = three_statement(a, ac)
    net_debt = float(ac["bs"]["debt"] - ac["bs"]["cash"])
    return dict(assumptions=a, actuals=ac, wacc=wc, projection=proj,
                dcf=dcf(proj, d, wacc, net_debt))


def sensitivity(session, waccs=None, gs=None):
    m = run_model(session)
    base_w = m["wacc"]["wacc"]
    waccs = waccs or [base_w + x for x in (-0.02, -0.01, 0.0, 0.01, 0.02)]
    d = dict(assumptions(session, "dcf"))
    gs = gs or [d["terminal_growth"] + x for x in (-0.01, -0.005, 0.0, 0.005, 0.01)]
    grid_ev, grid_eq = [], []
    for w in waccs:
        re, rq = [], []
        for g in gs:
            d2 = dict(d, terminal_growth=g, use_exit_multiple=0.0)
            r = dcf(m["projection"], d2, w, m["dcf"]["net_debt"])
            re.append(r["enterprise_value"]); rq.append(r["equity_value"])
        grid_ev.append(re); grid_eq.append(rq)
    return dict(waccs=waccs, growths=gs, ev=grid_ev, equity=grid_eq)


def scenarios(session):
    out = {}
    for name in ("scn_down", "base", "scn_up"):
        ov = {} if name == "base" else assumptions(session, name)
        r = run_model(session, ov)
        out[name] = dict(overrides=ov, ev=r["dcf"]["enterprise_value"], equity=r["dcf"]["equity_value"],
                         wacc=r["dcf"]["wacc"], revenue_y5=r["projection"][-1]["revenue"],
                         ebitda_y5=r["projection"][-1]["ebitda"], net_income_y5=r["projection"][-1]["net_income"],
                         cash_y5=r["projection"][-1]["bs"]["cash"])
    return out


def monte_carlo(session):
    mc = assumptions(session, "montecarlo")
    a, ac = derived_assumptions(session)
    w, d = assumptions(session, "wacc"), assumptions(session, "dcf")
    base_w = wacc_calc(w)["wacc"]
    net_debt = float(ac["bs"]["debt"] - ac["bs"]["cash"])
    rng = random.Random(int(mc["seed"]))
    evs, eqs = [], []
    for _ in range(int(mc["runs"])):
        a2 = dict(a)
        a2["revenue_growth"] = a["revenue_growth"] + rng.gauss(0, mc["growth_sd"])
        a2["opex_pct"] = a["opex_pct"] - rng.gauss(0, mc["margin_sd"])
        wacc = max(0.04, base_w + rng.gauss(0, mc["wacc_sd"]))
        g = rng.triangular(mc["g_min"], mc["g_max"], d["terminal_growth"])
        if wacc <= g + 0.01:
            wacc = g + 0.01
        proj = three_statement(a2, ac)
        r = dcf(proj, dict(d, terminal_growth=g, use_exit_multiple=0.0), wacc, net_debt)
        evs.append(r["enterprise_value"]); eqs.append(r["equity_value"])
    def pct(xs, q):
        s = sorted(xs); return s[min(len(s) - 1, int(q * len(s)))]
    mean = sum(evs) / len(evs)
    sd = math.sqrt(sum((x - mean) ** 2 for x in evs) / (len(evs) - 1))
    lo, hi = min(evs), max(evs)
    bins = 12
    width = (hi - lo) / bins or 1
    hist = [0] * bins
    for x in evs:
        hist[min(bins - 1, int((x - lo) / width))] += 1
    return dict(runs=len(evs), seed=int(mc["seed"]), mean_ev=mean, sd_ev=sd, p5=pct(evs, .05), p25=pct(evs, .25),
                p50=pct(evs, .5), p75=pct(evs, .75), p95=pct(evs, .95), mean_equity=sum(eqs) / len(eqs),
                prob_negative_equity=sum(1 for x in eqs if x < 0) / len(eqs),
                histogram=[dict(from_=lo + i * width, to=lo + (i + 1) * width, count=c) for i, c in enumerate(hist)])


def breakeven(session):
    b = assumptions(session, "breakeven")
    cm = b["price"] - b["variable_cost"]
    if cm <= 0:
        raise ValueError("Contribution margin must be positive")
    be_units = b["fixed_costs"] / cm
    target_units = (b["fixed_costs"] + b["target_profit"]) / cm
    actual_rev = b["actual_units"] * b["price"]
    return dict(contribution_margin=cm, cm_ratio=cm / b["price"], break_even_units=be_units,
                break_even_revenue=be_units * b["price"], target_units=target_units,
                margin_of_safety_units=b["actual_units"] - be_units,
                margin_of_safety_pct=(b["actual_units"] - be_units) / b["actual_units"],
                operating_profit=b["actual_units"] * cm - b["fixed_costs"],
                degree_of_operating_leverage=(b["actual_units"] * cm) / (b["actual_units"] * cm - b["fixed_costs"])
                if b["actual_units"] * cm != b["fixed_costs"] else None,
                curve=[dict(units=u, revenue=u * b["price"], total_cost=b["fixed_costs"] + u * b["variable_cost"],
                            profit=u * cm - b["fixed_costs"]) for u in
                       [round(be_units * k / 4) for k in range(0, 9)]])


def capital_structure(session):
    c = assumptions(session, "capstructure")
    w = assumptions(session, "wacc")
    ac = actuals(session)
    ebit = c.get("ebit") or float(ac["ebitda"] - ac["dep"])
    cap = c.get("total_capital") or float(ac["assets"])
    rows = []
    for dv in [i / 10 for i in range(0, 9)]:
        ew = 1 - dv
        bl = w["beta_u"] * (1 + (1 - w["tax"]) * dv / ew)
        ke = w["rf"] + bl * w["erp"] + w["size_premium"]
        kd = c["kd_base"] + c["kd_slope"] * dv ** 2
        debt = cap * dv
        interest = debt * kd
        wacc = ew * ke + dv * kd * (1 - w["tax"])
        rows.append(dict(debt_ratio=dv, levered_beta=bl, cost_of_equity=ke, cost_of_debt=kd, wacc=wacc,
                         debt=debt, interest=interest, interest_cover=(ebit / interest) if interest else None))
    best = min(rows, key=lambda r: r["wacc"])
    return dict(rows=rows, optimal_debt_ratio=best["debt_ratio"], optimal_wacc=best["wacc"], ebit=ebit, capital=cap)
