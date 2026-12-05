"""Corporate finance: appraisal, capital budgeting, debt capacity, financing cost, loan amortization,
financing alternatives, dividend analysis, business valuation and financial restructuring."""
from itertools import combinations

from sqlalchemy import select

from . import models as p
from . import modeling as md
from .modeling import irr, npv

CF_DEFAULTS = {
    "appraisal": {"capex": (3_500_000.0, "Initial investment (SAR)", "الاستثمار الأولي"),
                  "cf1": (900_000.0, "Net cash flow Y1", "التدفق ١"), "cf2": (1_100_000.0, "Net cash flow Y2", "التدفق ٢"),
                  "cf3": (1_250_000.0, "Net cash flow Y3", "التدفق ٣"), "cf4": (1_300_000.0, "Net cash flow Y4", "التدفق ٤"),
                  "cf5": (1_350_000.0, "Net cash flow Y5", "التدفق ٥"), "rate": (0.11, "Discount rate", "معدل الخصم"),
                  "reinvest": (0.07, "MIRR reinvestment rate", "معدل إعادة الاستثمار")},
    "capbudget": {"budget": (6_000_000.0, "Capital budget (SAR)", "ميزانية رأس المال"), "rate": (0.11, "Hurdle rate", "معدل الحد الأدنى"),
                  "p1_cost": (2_000_000.0, "Project 1 cost (new kitchen line)", "تكلفة مشروع ١"), "p1_cf": (620_000.0, "Project 1 annual CF", "تدفق مشروع ١"),
                  "p2_cost": (3_000_000.0, "Project 2 cost (camp units)", "تكلفة مشروع ٢"), "p2_cf": (900_000.0, "Project 2 annual CF", "تدفق مشروع ٢"),
                  "p3_cost": (1_500_000.0, "Project 3 cost (fleet)", "تكلفة مشروع ٣"), "p3_cf": (480_000.0, "Project 3 annual CF", "تدفق مشروع ٣"),
                  "p4_cost": (2_500_000.0, "Project 4 cost (ERP rollout)", "تكلفة مشروع ٤"), "p4_cf": (560_000.0, "Project 4 annual CF", "تدفق مشروع ٤"),
                  "p5_cost": (1_000_000.0, "Project 5 cost (cold storage)", "تكلفة مشروع ٥"), "p5_cf": (330_000.0, "Project 5 annual CF", "تدفق مشروع ٥"),
                  "years": (6.0, "Project life (years)", "عمر المشروع")},
    "debtcap": {"max_nd_ebitda": (3.0, "Max net debt / EBITDA", "أقصى دين صافي/EBITDA"), "min_dscr": (1.25, "Min DSCR", "أدنى DSCR"),
                "min_icr": (3.0, "Min interest cover", "أدنى تغطية فوائد"), "new_rate": (0.07, "Rate on new debt", "معدل الدين الجديد"),
                "new_tenor": (5.0, "Tenor of new debt (years)", "مدة الدين الجديد"), "existing_debt_service": (700_000.0, "Existing annual debt service", "خدمة الدين الحالية")},
    "loan": {"principal": (2_000_000.0, "Principal", "الأصل"), "rate": (0.07, "Annual rate", "المعدل السنوي"), "years": (5.0, "Tenor (years)", "المدة"),
             "type": (1.0, "1 annuity, 2 equal principal, 3 bullet", "١ قسط ثابت ٢ أصل ثابت ٣ دفعة واحدة"), "balloon_pct": (0.0, "Balloon % of principal", "دفعة نهائية %"),
             "payments_per_year": (12.0, "Payments per year", "عدد الدفعات")},
    "financing": {"need": (3_000_000.0, "Funding need (SAR)", "الاحتياج"), "tax": (0.05, "Tax rate", "الضريبة"),
                  "ke": (0.145, "Cost of equity", "تكلفة حقوق الملكية"),
                  "tl_rate": (0.072, "Term loan rate", "معدل القرض"), "tl_fee": (0.01, "Term loan upfront fee", "رسوم القرض"),
                  "mu_rate": (0.068, "Murabaha profit rate", "ربح المرابحة"), "mu_fee": (0.005, "Murabaha fee", "رسوم المرابحة"),
                  "su_rate": (0.062, "Sukuk coupon", "كوبون الصكوك"), "su_fee": (0.025, "Sukuk issuance cost", "تكلفة الإصدار"),
                  "ls_rate": (0.075, "Lease financing rate", "معدل التمويل الإيجاري"), "ls_fee": (0.0, "Lease fee", "رسوم"),
                  "years": (5.0, "Tenor (years)", "المدة")},
    "dividend": {"payout": (0.40, "Planned payout ratio", "نسبة التوزيع"), "wht_rate": (0.05, "WHT on non-resident share", "استقطاع"),
                 "foreign_share": (0.20, "Non-Saudi share", "الحصة غير السعودية"), "growth_target": (0.08, "Target growth", "النمو المستهدف"),
                 "min_cash": (500_000.0, "Minimum cash to retain", "الحد الأدنى للنقد")},
    "valuation": {"ev_ebitda": (6.5, "Peer EV/EBITDA", "مضاعف EV/EBITDA"), "pe": (9.0, "Peer P/E", "مضاعف الربحية"),
                  "w_dcf": (0.5, "Weight DCF", "وزن DCF"), "w_mult": (0.3, "Weight multiples", "وزن المضاعفات"),
                  "w_nav": (0.2, "Weight net assets", "وزن صافي الأصول"), "dlom": (0.15, "Discount for lack of marketability", "خصم عدم التسويق")},
    "restructure": {"haircut_pct": (0.10, "Lender haircut % of debt", "تخفيض الدين %"), "new_tenor": (7.0, "Reprofiled tenor (years)", "المدة الجديدة"),
                    "new_rate": (0.060, "Restructured rate", "المعدل الجديد"), "debt_to_equity_pct": (0.15, "Debt converted to equity %", "تحويل لحقوق ملكية %"),
                    "fees_pct": (0.01, "Restructuring fees % of debt", "رسوم"), "current_rate": (0.075, "Current rate", "المعدل الحالي"),
                    "current_tenor": (3.0, "Remaining current tenor", "المدة الحالية")},
}


def ca(session, model):
    out = {k: v[0] for k, v in CF_DEFAULTS[model].items()}
    for r in session.execute(select(p.ModelAssumption).where(p.ModelAssumption.model == model)).scalars():
        out[r.key] = r.value
    return out


def seed_cf_rows(session):
    for model, d in CF_DEFAULTS.items():
        for k, (v, en, ar) in d.items():
            session.add(p.ModelAssumption(model=model, key=k, value=float(v), label_en=en, label_ar=ar))


def set_cf(session, model, values):
    if model not in CF_DEFAULTS:
        raise ValueError("Unknown model")
    for k, v in values.items():
        if k not in CF_DEFAULTS[model]:
            raise ValueError(f"Unknown assumption {k}")
        row = session.execute(select(p.ModelAssumption).where(p.ModelAssumption.model == model, p.ModelAssumption.key == k)).scalars().first()
        if row:
            row.value = float(v)
        else:
            d = CF_DEFAULTS[model][k]
            session.add(p.ModelAssumption(model=model, key=k, value=float(v), label_en=d[1], label_ar=d[2]))
    session.flush()


def payback(cfs):
    cum = 0.0
    for t, cf in enumerate(cfs):
        prev = cum
        cum += cf
        if cum >= 0 and t > 0:
            return t - 1 + (-prev / cf if cf else 0)
    return None


def discounted_payback(cfs, r):
    return payback([cf / (1 + r) ** t for t, cf in enumerate(cfs)])


def mirr(cfs, finance, reinvest):
    n = len(cfs) - 1
    neg = sum(cf / (1 + finance) ** t for t, cf in enumerate(cfs) if cf < 0)
    pos = sum(cf * (1 + reinvest) ** (n - t) for t, cf in enumerate(cfs) if cf > 0)
    if neg == 0 or pos == 0:
        return None
    return (pos / -neg) ** (1 / n) - 1


def appraisal(session):
    a = ca(session, "appraisal")
    cfs = [-a["capex"]] + [a[f"cf{i}"] for i in range(1, 6)]
    r = a["rate"]
    n = npv(r, cfs)
    return dict(cash_flows=cfs, npv=n, irr=irr(cfs), pi=(n + a["capex"]) / a["capex"], payback=payback(cfs),
                discounted_payback=discounted_payback(cfs, r), mirr=mirr(cfs, r, a["reinvest"]), rate=r,
                decision="ACCEPT" if n > 0 else "REJECT")


def capital_budgeting(session):
    a = ca(session, "capbudget")
    n, r = int(a["years"]), a["rate"]
    projs = []
    for i in range(1, 6):
        cost, cf = a[f"p{i}_cost"], a[f"p{i}_cf"]
        cfs = [-cost] + [cf] * n
        v = npv(r, cfs)
        projs.append(dict(project=f"P{i}", cost=cost, annual_cf=cf, npv=v, irr=irr(cfs), pi=(v + cost) / cost))
    best, best_npv = (), -1e18
    for k in range(0, len(projs) + 1):
        for combo in combinations(projs, k):
            if sum(c["cost"] for c in combo) <= a["budget"]:
                tot = sum(c["npv"] for c in combo)
                if tot > best_npv:
                    best, best_npv = combo, tot
    chosen = {c["project"] for c in best}
    for pr in projs:
        pr["selected"] = pr["project"] in chosen
    return dict(projects=sorted(projs, key=lambda x: -x["pi"]), budget=a["budget"], selected=sorted(chosen),
                total_cost=sum(c["cost"] for c in best), total_npv=best_npv)


def pmt(rate, n, pv):
    return pv / n if rate == 0 else pv * rate / (1 - (1 + rate) ** -n)


def amortization(principal, annual_rate, years, kind=1, balloon_pct=0.0, per_year=12):
    n = int(round(years * per_year))
    r = annual_rate / per_year
    bal, rows = principal, []
    balloon = principal * balloon_pct
    for k in range(1, n + 1):
        interest = bal * r
        if kind == 3:
            princ = principal if k == n else 0.0
        elif kind == 2:
            princ = (principal - balloon) / n
        else:
            princ = pmt(r, n, principal - balloon / (1 + r) ** n) - interest
        if k == n and kind != 3:
            princ = bal if kind == 1 or balloon == 0 else princ + balloon
        pay = interest + princ
        bal = bal - princ
        rows.append(dict(period=k, opening=bal + princ, interest=interest, principal=princ, payment=pay, closing=max(bal, 0.0)))
    return rows


def loan(session):
    a = ca(session, "loan")
    rows = amortization(a["principal"], a["rate"], a["years"], int(a["type"]), a["balloon_pct"], int(a["payments_per_year"]))
    return dict(rows=rows, total_interest=sum(r["interest"] for r in rows), total_paid=sum(r["payment"] for r in rows),
                final_balance=rows[-1]["closing"])


def debt_capacity(session):
    a = ca(session, "debtcap")
    ac = md.actuals(session)
    ebitda, debt, cash = float(ac["ebitda"]), float(ac["bs"]["debt"]), float(ac["bs"]["cash"])
    ebit = ebitda - float(ac["dep"])
    nd = debt - cash
    max_nd = a["max_nd_ebitda"] * ebitda
    by_leverage = max_nd - nd
    n = int(a["new_tenor"])
    ann = lambda amt: pmt(a["new_rate"], n, amt)
    cfads = ebitda * 0.7  # cash available for debt service: EBITDA less 30% for tax, capex, working capital
    max_service = cfads / a["min_dscr"] - a["existing_debt_service"]
    by_dscr = max_service / (pmt(a["new_rate"], n, 1.0)) if max_service > 0 else 0.0
    total_int_cap = ebit / a["min_icr"]
    by_icr = (total_int_cap - debt * 0.07) / a["new_rate"]
    cap = max(0.0, min(by_leverage, by_dscr, by_icr))
    return dict(ebitda=ebitda, debt=debt, cash=cash, net_debt=nd, nd_ebitda=nd / ebitda if ebitda else None,
                by_leverage=by_leverage, by_dscr=by_dscr, by_icr=by_icr, additional_capacity=cap,
                binding=min((("LEVERAGE", by_leverage), ("DSCR", by_dscr), ("ICR", by_icr)), key=lambda x: x[1])[0],
                cfads_assumption="CFADS = 70% of EBITDA (30% for tax, capex and working capital)")


def financing_alternatives(session):
    a = ca(session, "financing")
    need, n, tax = a["need"], int(a["years"]), a["tax"]
    out = []
    for key, name in (("tl", "Term loan (annuity)"), ("mu", "Murabaha (annuity)"), ("su", "Sukuk (bullet)"), ("ls", "Lease financing (annuity)")):
        rate, fee = a[f"{key}_rate"], a[f"{key}_fee"]
        kind = 3 if key == "su" else 1
        rows = amortization(need, rate, n, kind, 0.0, 1)
        flows = [need * (1 - fee)] + [-r["payment"] for r in rows]
        allin = irr(flows)
        out.append(dict(option=name, rate=rate, fee=fee, all_in_cost=allin, after_tax_cost=allin * (1 - tax),
                        total_interest=sum(r["interest"] for r in rows), total_cost=sum(r["interest"] for r in rows) + need * fee,
                        first_year_payment=rows[0]["payment"]))
    out.append(dict(option="Equity", rate=a["ke"], fee=0.0, all_in_cost=a["ke"], after_tax_cost=a["ke"], total_interest=0.0,
                    total_cost=need * ((1 + a["ke"]) ** n - 1), first_year_payment=0.0))
    return dict(options=sorted(out, key=lambda x: x["after_tax_cost"]), need=need)


def dividend_analysis(session):
    a = ca(session, "dividend")
    ac = md.actuals(session)
    ni, eq = float(ac["net_income"]), float(ac["equity"])
    cash = float(ac["bs"]["cash"])
    div = ni * a["payout"]
    roe = ni / eq
    retention = 1 - a["payout"]
    wht = div * a["foreign_share"] * a["wht_rate"]
    return dict(net_income=ni, equity=eq, payout=a["payout"], dividend=div, dividend_cover=ni / div if div else None,
                roe=roe, sustainable_growth=roe * retention, target_growth=a["growth_target"],
                growth_gap=roe * retention - a["growth_target"], withholding_tax=wht, cash=cash,
                cash_after_dividend=cash - div, min_cash=a["min_cash"], affordable=cash - div >= a["min_cash"],
                max_dividend_by_cash=max(0.0, cash - a["min_cash"]))


def business_valuation(session):
    a = ca(session, "valuation")
    ac = md.actuals(session)
    model = md.run_model(session)
    ebitda, ni = float(ac["ebitda"]), float(ac["net_income"])
    net_debt = float(ac["bs"]["debt"] - ac["bs"]["cash"])
    dcf_eq = model["dcf"]["equity_value"]
    mult_eq = ebitda * a["ev_ebitda"] - net_debt
    pe_eq = ni * a["pe"]
    nav = float(ac["equity"])
    blended = (a["w_dcf"] * dcf_eq + a["w_mult"] * (mult_eq + pe_eq) / 2 + a["w_nav"] * nav) / (a["w_dcf"] + a["w_mult"] + a["w_nav"])
    return dict(methods=[dict(method="DCF", equity=dcf_eq), dict(method="EV/EBITDA multiple", equity=mult_eq),
                         dict(method="P/E multiple", equity=pe_eq), dict(method="Adjusted net assets", equity=nav)],
                blended_equity=blended, marketable_value=blended, value_after_dlom=blended * (1 - a["dlom"]),
                low=min(dcf_eq, mult_eq, pe_eq, nav), high=max(dcf_eq, mult_eq, pe_eq, nav))


def restructuring(session):
    a = ca(session, "restructure")
    ac = md.actuals(session)
    debt, ebitda = float(ac["bs"]["debt"]), float(ac["ebitda"])
    ebit = ebitda - float(ac["dep"])
    before_service = pmt(a["current_rate"], max(1, int(a["current_tenor"])), debt)
    new_debt = debt * (1 - a["haircut_pct"] - a["debt_to_equity_pct"])
    fees = debt * a["fees_pct"]
    after_service = pmt(a["new_rate"], int(a["new_tenor"]), new_debt)
    pv_before = sum(before_service / (1 + a["new_rate"]) ** t for t in range(1, int(a["current_tenor"]) + 1))
    pv_after = sum(after_service / (1 + a["new_rate"]) ** t for t in range(1, int(a["new_tenor"]) + 1)) + fees
    return dict(debt_before=debt, debt_after=new_debt, equity_issued=debt * a["debt_to_equity_pct"], haircut=debt * a["haircut_pct"],
                fees=fees, service_before=before_service, service_after=after_service,
                dscr_before=ebitda * 0.7 / before_service, dscr_after=ebitda * 0.7 / after_service,
                icr_before=ebit / (debt * a["current_rate"]) if debt else None,
                icr_after=ebit / (new_debt * a["new_rate"]) if new_debt else None,
                pv_debt_service_before=pv_before, pv_debt_service_after=pv_after, pv_saving=pv_before - pv_after)
