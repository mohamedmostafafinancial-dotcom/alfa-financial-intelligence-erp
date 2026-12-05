"""Advanced IFRS engine. Each standard has: policy configuration, a calculation, journal lines,
disclosure rows and a reconciliation. Journals are posted to the ALFA group ledger (source IFRS-xx) for
FY2026 periods so the FY2025 Phase 1 statements stay untouched.

Scope notes (honest limits): IFRS 15 uses the input method with a single transaction-price allocation;
IFRS 16 has no modifications/remeasurements; IFRS 9 ECL uses a provision matrix for receivables and a
PD x LGD x EAD formula for instruments; IAS 16 supports the cost model only; IAS 12 uses one rate.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from .. import models as m
from ..ledger import balance
from . import models as p
from .core import D, ZERO, q2
from .fx import gpost

DEFAULT_POLICIES = [
    ("IFRS15", "vc_method", "EXPECTED_VALUE", "Variable consideration estimate method (EXPECTED_VALUE | MOST_LIKELY)"),
    ("IFRS16", "short_term_exemption", "YES", "Apply IFRS 16.5(a) short-term lease exemption"),
    ("IFRS16", "low_value_exemption", "YES", "Apply IFRS 16.5(b) low-value exemption"),
    ("IFRS9", "ecl_model", "PROVISION_MATRIX", "Simplified approach for trade receivables (IFRS 9.5.5.15)"),
    ("IAS2", "cost_formula", "WEIGHTED_AVERAGE", "Inventory cost formula (IAS 2.25)"),
    ("IAS16", "measurement_model", "COST", "Cost model; revaluation model is not implemented"),
    ("IAS36", "goodwill_first", "YES", "Allocate impairment to goodwill first (IAS 36.104)"),
    ("IAS37", "recognition_threshold", "0.50", "'Probable' = more likely than not (probability > threshold)"),
    ("IAS12", "income_tax_rate", "0.20", "Statutory income tax rate on non-Saudi share of profits"),
    ("IAS12", "zakat_rate", "0.025", "Zakat rate on the Saudi/GCC share of the zakat base"),
]


def policy(session, standard, key, default=None):
    r = session.execute(select(p.IfrsPolicy).where(p.IfrsPolicy.standard == standard,
                                                   p.IfrsPolicy.key == key)).scalars().first()
    return r.value if r else default


def set_policy(session, standard, key, value):
    r = session.execute(select(p.IfrsPolicy).where(p.IfrsPolicy.standard == standard,
                                                   p.IfrsPolicy.key == key)).scalars().first()
    if not r:
        raise ValueError("Unknown policy")
    r.value = str(value)
    session.flush()
    return r


def _post(session, standard, on, tag, desc, lines, user="system"):
    """Post once per (standard, tag): idempotent."""
    src = standard
    dup = session.execute(select(p.GJournal).where(p.GJournal.source == src,
                          p.GJournal.description.like(f"[{tag}]%"))).scalars().first()
    if dup:
        return dup
    return gpost(session, "ALFA", on, f"[{tag}] {desc}", lines, source=src, user=user)


# ================================================================ IFRS 15
def ifrs15(session, as_of: date):
    out = []
    method = policy(session, "IFRS15", "vc_method", "EXPECTED_VALUE")
    for c in session.execute(select(p.Ifrs15Contract).order_by(p.Ifrs15Contract.code)).scalars():
        obs = session.execute(select(p.Ifrs15Obligation).where(p.Ifrs15Obligation.contract_id == c.id)).scalars().all()
        vc = D(c.variable_consideration or 0) * (D("1") - D(str(c.vc_constraint_pct)))
        price = D(c.transaction_price) + q2(vc)
        ssp_total = sum((D(o.standalone_price) for o in obs), ZERO)
        rows, total_rev = [], ZERO
        for o in obs:
            alloc = q2(price * D(o.standalone_price) / ssp_total) if ssp_total else ZERO
            rev = q2(alloc * D(str(o.progress_pct))) if o.method == "OVER_TIME" else (alloc if o.delivered else ZERO)
            total_rev += rev
            rows.append(dict(obligation=o.name, method=o.method, ssp=D(o.standalone_price), allocated=alloc,
                             progress=o.progress_pct, revenue=rev))
        billed = D(c.billed_to_date or 0)
        net = total_rev - billed   # >0 contract asset, <0 contract liability
        out.append(dict(code=c.code, customer=c.customer, price=price, constrained=q2(D(c.variable_consideration or 0) - vc),
                        obligations=rows, revenue=total_rev, billed=billed, contract_asset=max(net, ZERO),
                        contract_liability=max(-net, ZERO), vc_method=method))
    return out


def ifrs15_journal(session, as_of: date, user="system"):
    tot = ifrs15(session, as_of)
    rev = sum((c["revenue"] for c in tot), ZERO)
    billed = sum((c["billed"] for c in tot), ZERO)
    asset = sum((c["contract_asset"] for c in tot), ZERO)
    liab = sum((c["contract_liability"] for c in tot), ZERO)
    lines = []
    lines.append({"account": "1201", "debit": billed})
    if asset:
        lines.append({"account": "1491", "debit": asset})
    if liab:
        lines.append({"account": "2191", "credit": liab})
    lines.append({"account": "4101", "credit": rev})
    return _post(session, "IFRS15", as_of, f"IFRS15-{as_of}", "Revenue recognition IFRS 15", lines, user), dict(
        revenue=rev, billed=billed, contract_asset=asset, contract_liability=liab)


# ================================================================ IFRS 16
def lease_schedule(l: p.Lease):
    """Monthly-step schedule. Returns dict(liability0, rows, total_payments)."""
    n = l.term_months // l.period_months
    r = (D("1") + D(str(l.ibr))) ** (D(l.period_months) / D(12)) - D("1")
    pay = D(l.payment)
    pv = ZERO
    for k in range(n):
        t = k if l.in_advance else k + 1
        pv += pay / (D("1") + r) ** t
    liab = q2(pv)
    bal = liab
    rows = []
    dep_total = liab
    for k in range(n):
        if l.in_advance:
            bal -= pay
            interest = q2(bal * r)
            bal += interest
            closing = q2(bal)
        else:
            interest = q2(bal * r)
            bal = bal + interest - pay
            closing = q2(bal)
        rows.append(dict(period=k + 1, opening=None, interest=interest, payment=pay, closing=closing))
    # fix openings
    prev = liab
    for row in rows:
        row["opening"] = prev
        prev = row["closing"]
    return dict(liability0=liab, rows=rows, total_payments=pay * n, rou=liab,
                dep_per_period=q2(liab / n) if n else ZERO, rate=r)


def ifrs16(session, as_of: date):
    out = []
    ex_st = policy(session, "IFRS16", "short_term_exemption", "YES") == "YES"
    ex_lv = policy(session, "IFRS16", "low_value_exemption", "YES") == "YES"
    for l in session.execute(select(p.Lease).order_by(p.Lease.code)).scalars():
        months_elapsed = max(0, (as_of.year - l.start.year) * 12 + as_of.month - l.start.month + 1)
        periods = min(l.term_months // l.period_months, months_elapsed // l.period_months)
        exempt = (l.short_term and ex_st) or (l.low_value and ex_lv)
        if exempt:
            n = l.term_months // l.period_months
            out.append(dict(code=l.code, description=l.description, exempt=True, expense_to_date=D(l.payment) * periods,
                            liability=ZERO, rou_nbv=ZERO, interest=ZERO, depreciation=ZERO, periods=periods,
                            current_liability=ZERO, undiscounted_remaining=ZERO))
            continue
        sch = lease_schedule(l)
        rows = sch["rows"][:periods]
        interest = sum((r["interest"] for r in rows), ZERO)
        dep = q2(sch["dep_per_period"] * periods)
        liab = rows[-1]["closing"] if rows else sch["liability0"]
        nxt = sch["rows"][periods:periods + max(1, 12 // l.period_months)]
        cur = q2(sum((D(l.payment) for _ in nxt), ZERO) - sum((r["interest"] for r in nxt), ZERO))
        remaining = D(l.payment) * (l.term_months // l.period_months - periods)
        out.append(dict(code=l.code, description=l.description, exempt=False, initial_liability=sch["liability0"],
                        liability=liab, rou_nbv=q2(sch["rou"] - dep), interest=interest, depreciation=dep,
                        periods=periods, current_liability=min(cur, liab), undiscounted_remaining=remaining,
                        total_payments=sch["total_payments"]))
    return out


def ifrs16_journals(session, as_of: date, user="system"):
    """Commencement entries (once per lease) and the period's interest + depreciation + payment."""
    posted = []
    for l in session.execute(select(p.Lease)).scalars():
        if (l.short_term and policy(session, "IFRS16", "short_term_exemption") == "YES") or \
           (l.low_value and policy(session, "IFRS16", "low_value_exemption") == "YES"):
            if l.start <= as_of:
                posted.append(_post(session, "IFRS16", as_of, f"{l.code}-{as_of:%Y-%m}", f"Exempt lease expense {l.code}",
                                    [{"account": "6102", "debit": l.payment}, {"account": "1102", "credit": l.payment}], user))
            continue
        sch = lease_schedule(l)
        if l.start <= as_of:
            posted.append(_post(session, "IFRS16", l.start, f"{l.code}-COMMENCE", f"Lease commencement {l.code}",
                                [{"account": "1702", "debit": sch["liability0"]}, {"account": "2404", "credit": sch["liability0"]}], user))
            k = (as_of.year - l.start.year) * 12 + as_of.month - l.start.month
            if 0 <= k < l.term_months // l.period_months:
                row = sch["rows"][k]
                lines = [{"account": "8104", "debit": row["interest"]},
                         {"account": "2404", "debit": row["payment"] - row["interest"]},
                         {"account": "1102", "credit": row["payment"]}]
                posted.append(_post(session, "IFRS16", as_of, f"{l.code}-{as_of:%Y-%m}-PAY", f"Lease payment {l.code}", lines, user))
                posted.append(_post(session, "IFRS16", as_of, f"{l.code}-{as_of:%Y-%m}-DEP", f"ROU depreciation {l.code}",
                                    [{"account": "6901", "debit": sch["dep_per_period"]}, {"account": "1557", "credit": sch["dep_per_period"]}], user))
    return posted


# ================================================================ IFRS 9
def eir(initial, flows):
    """Effective interest rate: rate r with PV(flows) = initial (bisection)."""
    lo, hi = -0.5, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        pv = sum(cf / (1 + mid) ** t for t, cf in flows)
        if pv > initial:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def instrument_schedule(i: p.FinInstrument):
    principal, cost = float(i.principal), float(i.transaction_cost or 0)
    initial = principal - cost
    flows = [(t, principal * i.coupon_rate + (principal if t == i.term_years else 0)) for t in range(1, i.term_years + 1)]
    r = eir(initial, flows)
    bal, rows = initial, []
    for t, cf in flows:
        interest = bal * r
        bal = bal + interest - cf
        rows.append(dict(year=t, interest=q2(interest), cash=q2(cf), closing=q2(bal)))
    return dict(initial=q2(initial), eir=r, rows=rows)


def ifrs9(session, as_of: date):
    out = []
    for i in session.execute(select(p.FinInstrument).order_by(p.FinInstrument.code)).scalars():
        years = max(0, min(i.term_years, as_of.year - i.start.year - ((as_of.month, as_of.day) < (i.start.month, i.start.day))))
        sch = instrument_schedule(i)
        if i.classification == "AC":
            cv = sch["rows"][years - 1]["closing"] if years >= 1 else sch["initial"]
        else:
            cv = D(i.fair_value or i.principal)
        ead = cv
        stage = i.stage or 1
        if stage == 1:
            ecl = ead * D(str(i.pd)) * D(str(i.lgd))
        elif stage == 2:
            life_pd = 1 - (1 - i.pd) ** max(1, i.term_years - years)
            ecl = ead * D(str(life_pd)) * D(str(i.lgd))
        else:
            ecl = ead * D(str(i.lgd))
        if i.classification == "FVTPL":
            ecl = ZERO
        out.append(dict(code=i.code, description=i.description, classification=i.classification, stage=stage,
                        eir=sch["eir"], carrying=q2(cv), ecl=q2(ecl),
                        fair_value_gain=q2(D(i.fair_value) - D(i.principal)) if i.classification != "AC" and i.fair_value else ZERO))
    return out


def ecl_receivables(session, as_of: date):
    """Provision matrix on Phase 1 receivable ageing (the same open-invoice logic as the AR ageing report)."""
    from ..reports import _aging
    _, buckets = _aging(session, "AR", as_of)
    names = ["CURRENT", "1-30", "31-60", "61-90", "90+"]
    matrix = {r.bucket: r for r in session.execute(select(p.EclMatrix)).scalars()}
    rows, total = [], ZERO
    for nm, b in zip(names, buckets):
        mx = matrix.get(nm)
        rate = (mx.loss_rate + mx.forward_adj) if mx else 0.0
        amt = q2(D(b) * D(str(rate)))
        total += amt
        rows.append(dict(bucket=nm, exposure=D(b), loss_rate=rate, ecl=amt))
    allowance = -balance(session, "1206", upto=as_of)   # GL allowance (credit balance as positive)
    return dict(rows=rows, required=total, gl_allowance=D(allowance), shortfall=total - D(allowance))


def ecl_journal(session, as_of: date, user="system"):
    e = ecl_receivables(session, as_of)
    sf = q2(e["shortfall"])
    if sf == 0:
        return None, e
    lines = [{"account": "6193", "debit": sf}, {"account": "1206", "credit": sf}] if sf > 0 else \
            [{"account": "1206", "debit": -sf}, {"account": "6193", "credit": -sf}]
    return _post(session, "IFRS9", as_of, f"ECL-{as_of}", "Expected credit loss true-up", lines, user), e


# ================================================================ IAS 2
def ias2(session, as_of: date):
    rows, total = [], ZERO
    for t in session.execute(select(p.NrvTest).order_by(p.NrvTest.item_code)).scalars():
        nrv = D(t.selling_price_unit) - D(t.cost_to_sell_unit or 0)
        cost = D(t.cost_unit)
        wd = max(ZERO, (cost - nrv)) * D(str(t.qty))
        total += wd
        rows.append(dict(item=t.item_code, description=t.description, qty=t.qty, cost=cost, nrv=nrv,
                         carrying=q2(min(cost, nrv) * D(str(t.qty))), writedown=q2(wd)))
    return dict(rows=rows, writedown=q2(total))


def ias2_journal(session, as_of, user="system"):
    r = ias2(session, as_of)
    if r["writedown"] == 0:
        return None, r
    return _post(session, "IAS2", as_of, f"NRV-{as_of}", "Inventory write-down to NRV",
                 [{"account": "5191", "debit": r["writedown"]}, {"account": "1306", "credit": r["writedown"]}], user), r


# ================================================================ IAS 16 (cost model)
def ias16(session, as_of: date):
    """Fixed-asset roll-forward from the register, reconciled to GL (1501-1508 cost, 1551-1557 accumulated)."""
    cost = D(sum((D(a.cost) for a in session.execute(select(m.FixedAsset)).scalars()), ZERO))
    gl_cost = D(balance(session, "15", upto=as_of, side="d"))
    reg_nbv = ZERO
    rows = []
    cats = {c.id: c for c in session.execute(select(m.AssetCategory)).scalars()}
    by_cat = defaultdict(lambda: [ZERO, ZERO])
    for a in session.execute(select(m.FixedAsset)).scalars():
        acc = session.execute(select(m.DepreciationLine.amount).where(
            m.DepreciationLine.asset_id == a.id,
            (m.DepreciationLine.year * 100 + m.DepreciationLine.month) <= as_of.year * 100 + as_of.month)).scalars().all()
        accum = sum((D(x) for x in acc), ZERO) + D(a.opening_accum or 0)
        if a.disposal_date and a.disposal_date <= as_of:
            continue
        by_cat[cats[a.category_id].name_en if a.category_id in cats else "Other"][0] += D(a.cost)
        by_cat[cats[a.category_id].name_en if a.category_id in cats else "Other"][1] += accum
    for nm, (c, ac) in sorted(by_cat.items()):
        rows.append(dict(category=nm, cost=c, accumulated=ac, nbv=c - ac))
        reg_nbv += c - ac
    return dict(rows=rows, register_nbv=reg_nbv, gl_nbv=gl_cost, model=policy(session, "IAS16", "measurement_model", "COST"),
                difference=reg_nbv - gl_cost)


# ================================================================ IAS 36
def ias36(session, as_of: date):
    out = []
    for t in session.execute(select(p.ImpairmentTest).order_by(p.ImpairmentTest.cgu)).scalars():
        cfs = [float(x) for x in t.cash_flows.split(",")]
        r, g = t.discount_rate, t.terminal_growth
        pv = sum(cf / (1 + r) ** (i + 1) for i, cf in enumerate(cfs))
        tv = cfs[-1] * (1 + g) / (r - g) / (1 + r) ** len(cfs)
        viu = q2(pv + tv)
        recoverable = max(viu, D(t.fvlcd))
        carrying = D(t.carrying_amount) + D(t.goodwill or 0)
        loss = max(ZERO, carrying - recoverable)
        gw_part = min(loss, D(t.goodwill or 0)) if policy(session, "IAS36", "goodwill_first", "YES") == "YES" else ZERO
        out.append(dict(cgu=t.cgu, carrying=carrying, goodwill=D(t.goodwill or 0), viu=viu, fvlcd=D(t.fvlcd),
                        recoverable=q2(recoverable), impairment=q2(loss), to_goodwill=q2(gw_part),
                        to_other_assets=q2(loss - gw_part), headroom=q2(recoverable - carrying)))
    return out


def ias36_journal(session, as_of, user="system"):
    res = ias36(session, as_of)
    loss = sum((r["impairment"] for r in res), ZERO)
    if loss == 0:
        return None, res
    acc = sum((r["to_other_assets"] for r in res), ZERO)
    gw = sum((r["to_goodwill"] for r in res), ZERO)
    lines = [{"account": "6192", "debit": loss}]
    if gw:
        lines.append({"account": "1601", "credit": gw})
    if acc:
        lines.append({"account": "1554", "credit": acc})
    return _post(session, "IAS36", as_of, f"IMP-{as_of}", "Impairment loss", lines, user), res


# ================================================================ IAS 37
def ias37(session, as_of: date):
    thr = float(policy(session, "IAS37", "recognition_threshold", "0.50"))
    rows, to_book = [], ZERO
    for pr in session.execute(select(p.Provision).order_by(p.Provision.id)).scalars():
        pv = q2(D(pr.best_estimate) / (D("1") + D(str(pr.discount_rate))) ** D(str(pr.years_to_settle)))
        if pr.category == "PROVISION" and pr.probability > thr:
            treat, amount = "RECOGNISE", pv
        elif pr.category in ("PROVISION", "CONTINGENT_LIABILITY") and pr.probability >= 0.10:
            treat, amount = "DISCLOSE_CONTINGENT_LIABILITY", ZERO
        elif pr.category == "CONTINGENT_ASSET" and pr.probability >= 0.95:
            treat, amount = "RECOGNISE_ASSET", ZERO
        elif pr.category == "CONTINGENT_ASSET" and pr.probability > thr:
            treat, amount = "DISCLOSE_CONTINGENT_ASSET", ZERO
        else:
            treat, amount = "NO_ACTION", ZERO
        adj = amount - D(pr.carried or 0) if treat == "RECOGNISE" else ZERO
        to_book += adj
        rows.append(dict(description=pr.description, category=pr.category, probability=pr.probability,
                         best_estimate=D(pr.best_estimate), present_value=pv, treatment=treat, carried=D(pr.carried or 0),
                         adjustment=q2(adj)))
    return dict(rows=rows, adjustment=q2(to_book))


def ias37_journal(session, as_of, user="system"):
    r = ias37(session, as_of)
    a = r["adjustment"]
    if a == 0:
        return None, r
    lines = [{"account": "6191", "debit": a}, {"account": "2192", "credit": a}] if a > 0 else \
            [{"account": "2192", "debit": -a}, {"account": "6191", "credit": -a}]
    return _post(session, "IAS37", as_of, f"PROV-{as_of}", "Provision movement", lines, user), r


# ================================================================ IAS 12
def ias12(session, as_of: date, accounting_profit=None):
    rate = D(policy(session, "IAS12", "income_tax_rate", "0.20"))
    rows, dtl, dta = [], ZERO, ZERO
    for t in session.execute(select(p.TempDiff).order_by(p.TempDiff.id)).scalars():
        share = D(str(t.taxable_share))
        diff = D(t.carrying) - D(t.tax_base)
        if t.kind == "ASSET":
            taxable, deductible = (diff if diff > 0 else ZERO), (-diff if diff < 0 else ZERO)
        else:
            taxable, deductible = (-diff if diff < 0 else ZERO), (diff if diff > 0 else ZERO)
        d_l, d_a = q2(taxable * rate * share), q2(deductible * rate * share)
        dtl += d_l
        dta += d_a
        rows.append(dict(description=t.description, kind=t.kind, carrying=D(t.carrying), tax_base=D(t.tax_base),
                         taxable=taxable, deductible=deductible, dtl=d_l, dta=d_a))
    if accounting_profit is None:
        from ..reports import YEAR
        accounting_profit = -(balance(session, "4", upto=date(YEAR, 12, 31), side="d", since=date(YEAR, 1, 1)) +
                              balance(session, "5", upto=date(YEAR, 12, 31), side="d", since=date(YEAR, 1, 1)) +
                              balance(session, "6", upto=date(YEAR, 12, 31), side="d", since=date(YEAR, 1, 1)) +
                              balance(session, "7", upto=date(YEAR, 12, 31), side="d", since=date(YEAR, 1, 1)) +
                              balance(session, "8", upto=date(YEAR, 12, 31), side="d", since=date(YEAR, 1, 1)))
    share = D(str(next((t.taxable_share for t in session.execute(select(p.TempDiff)).scalars()), 0.0)))
    current = q2(D(accounting_profit) * rate * share)
    zakat_rate = D(policy(session, "IAS12", "zakat_rate", "0.025"))
    return dict(rows=rows, dtl=dtl, dta=dta, net_deferred=dtl - dta, current_tax=current, rate=rate,
                accounting_profit=q2(D(accounting_profit)), zakat_rate=zakat_rate,
                rate_reconciliation=[("Accounting profit", q2(D(accounting_profit))),
                                     ("Tax at statutory rate on taxable share", current),
                                     ("Deferred tax (net DTL - DTA)", dtl - dta),
                                     ("Total income tax expense", current + dtl - dta)])


def ias12_journal(session, as_of, user="system"):
    r = ias12(session, as_of)
    lines = []
    if r["dtl"] - r["dta"] != 0:
        n = q2(r["dtl"] - r["dta"])
        lines += [{"account": "6195", "debit": n}, {"account": "2391", "credit": n}] if n > 0 else \
                 [{"account": "1721", "debit": -n}, {"account": "6195", "credit": -n}]
    if not lines:
        return None, r
    return _post(session, "IAS12", as_of, f"DT-{as_of}", "Deferred tax", lines, user), r


def run_all(session, as_of: date, user="system"):
    """Run every IFRS journal generator for the period; returns list of (standard, journal ref or None)."""
    res = []
    j, _ = ifrs15_journal(session, as_of, user)
    res.append(("IFRS15", j.ref if j else None))
    for j in ifrs16_journals(session, as_of, user):
        res.append(("IFRS16", j.ref))
    for std, fn in (("IFRS9", ecl_journal), ("IAS2", ias2_journal), ("IAS36", ias36_journal),
                    ("IAS37", ias37_journal), ("IAS12", ias12_journal)):
        j, _ = fn(session, as_of, user)
        res.append((std, j.ref if j else None))
    return res
