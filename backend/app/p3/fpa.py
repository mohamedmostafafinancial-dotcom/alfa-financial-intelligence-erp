"""Module E: FP&A. Versioned budgets, rolling forecasts, scenarios, variance analysis."""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select

from ..accounting import audit as audit_log
from . import models as t

D = Decimal
ZERO = D("0.00")


def q2(x):
    return D(str(x)).quantize(D("0.01"), rounding=ROUND_HALF_UP)


class FpaError(Exception):
    pass


def create_version(session, name, kind, year, lines, user, reason=None, tenant="default"):
    """lines: [{account_code, month 1-12, amount, department?, project_code?}]. A new version of an existing
    name supersedes the previous approved one only once it is approved (never edits history)."""
    if kind not in ("ANNUAL", "ROLLING", "FORECAST"):
        raise FpaError("kind must be ANNUAL, ROLLING or FORECAST")
    last = session.execute(select(t.BudgetVersion).where(t.BudgetVersion.name == name, t.BudgetVersion.tenant_id == tenant)
                           .order_by(t.BudgetVersion.version.desc())).scalars().first()
    v = t.BudgetVersion(name=name, kind=kind, year=year, version=(last.version + 1) if last else 1,
                        reason=reason if last else None, created_by=user, tenant_id=tenant)
    if last and not reason:
        raise FpaError("a revision needs a reason")
    session.add(v)
    session.flush()
    for l in lines:
        if not 1 <= l["month"] <= 12:
            raise FpaError("month must be 1-12")
        session.add(t.BudgetLine(version_id=v.id, account_code=l["account_code"], month=l["month"], amount=q2(l["amount"]),
                                 department=l.get("department"), project_code=l.get("project_code"), tenant_id=tenant))
    session.flush()
    audit_log(session, user, "BUDGET_VERSION_CREATE", "p3_budget_version", v.id, dict(name=name, version=v.version))
    return v


def approve_version(session, version_id, user):
    v = session.get(t.BudgetVersion, version_id)
    if user == v.created_by:
        raise FpaError("budget approver must differ from the preparer")
    for o in session.execute(select(t.BudgetVersion).where(t.BudgetVersion.name == v.name, t.BudgetVersion.status == "APPROVED",
                                                           t.BudgetVersion.tenant_id == v.tenant_id)).scalars():
        o.status = "SUPERSEDED"
    v.status, v.approved_by = "APPROVED", user
    audit_log(session, user, "BUDGET_VERSION_APPROVE", "p3_budget_version", v.id)
    return v


def version_totals(session, version_id):
    out = defaultdict(lambda: [ZERO] * 12)
    for l in session.execute(select(t.BudgetLine).where(t.BudgetLine.version_id == version_id)).scalars():
        out[l.account_code][l.month - 1] += D(l.amount)
    return dict(out)


def variance(actual: dict, plan: dict, favourable_if_higher: dict = None, materiality_pct=0.05, materiality_abs=0):
    """actual/plan: {key: amount}. Variance = actual - plan; the favourable flag depends on the line nature
    (revenue: higher is favourable; cost: lower is favourable). Lines above BOTH thresholds are flagged
    material. Returns per-line rows and the total financial impact of material deviations."""
    fav = favourable_if_higher or {}
    rows, impact = [], ZERO
    for k in sorted(set(actual) | set(plan)):
        a, p = D(str(actual.get(k, 0))), D(str(plan.get(k, 0)))
        var = a - p
        pct = (var / abs(p)) if p else None
        material = abs(var) >= D(str(materiality_abs)) and (pct is None and var != 0 or pct is not None and abs(pct) >= D(str(materiality_pct)))
        up_good = fav.get(k, True)
        favourable = (var >= 0) == up_good if var != 0 else None
        if material:
            impact += var if up_good else -var     # impact on profit
        rows.append(dict(key=k, actual=q2(a), plan=q2(p), variance=q2(var), pct=q2(pct * 100) if pct is not None else None,
                         favourable=favourable, material=material))
    return dict(rows=rows, profit_impact_of_material=q2(impact), material_count=sum(1 for r in rows if r["material"]))


def ytd(series_actual: list, series_plan: list, through_month: int):
    a = sum((D(str(x)) for x in series_actual[:through_month]), ZERO)
    p = sum((D(str(x)) for x in series_plan[:through_month]), ZERO)
    return dict(actual=q2(a), plan=q2(p), variance=q2(a - p))


def rolling_forecast(actual_months: list, plan_months: list, horizon=12, method="PLAN_RUNRATE"):
    """Actuals for closed months, then for open months: plan scaled by the actual/plan ratio of closed
    months (PLAN_RUNRATE) or the trailing 3-month average (TRAILING3). 12-month rolling window."""
    n = len(actual_months)
    if n == 0 or n > len(plan_months):
        raise FpaError("need 1..%d actual months" % len(plan_months))
    out = [D(str(x)) for x in actual_months]
    ratio = (sum(out, D("0")) / sum((D(str(p)) for p in plan_months[:n]), D("0"))) if sum((D(str(p)) for p in plan_months[:n]), D("0")) else D(1)
    for i in range(n, horizon):
        if method == "TRAILING3":
            out.append(sum(out[-3:], D("0")) / min(3, len(out)))
        else:
            out.append(D(str(plan_months[i % len(plan_months)])) * ratio)
    return [q2(x) for x in out]


def scenario(base: dict, drivers: dict):
    """base: {revenue, variable_cost, fixed_cost, ...}; drivers: {revenue_growth, variable_cost_ratio_change, fixed_cost_change}.
    Deterministic scenario P&L."""
    rev = D(str(base["revenue"])) * (1 + D(str(drivers.get("revenue_growth", 0))))
    vc_ratio = D(str(base["variable_cost"])) / D(str(base["revenue"])) + D(str(drivers.get("variable_cost_ratio_change", 0)))
    vc = rev * vc_ratio
    fc = D(str(base["fixed_cost"])) * (1 + D(str(drivers.get("fixed_cost_change", 0))))
    return dict(revenue=q2(rev), variable_cost=q2(vc), contribution=q2(rev - vc), fixed_cost=q2(fc), operating_profit=q2(rev - vc - fc))


STANDARD_SCENARIOS = {"BASE": {}, "OPTIMISTIC": dict(revenue_growth=0.10, variable_cost_ratio_change=-0.01, fixed_cost_change=0.02),
                      "PESSIMISTIC": dict(revenue_growth=-0.10, variable_cost_ratio_change=0.02, fixed_cost_change=0.0)}


def scenario_set(base: dict, custom: dict = None):
    sc = dict(STANDARD_SCENARIOS)
    sc.update(custom or {})
    return {k: scenario(base, v) for k, v in sc.items()}     # driver values are ASSUMPTIONS, editable


def payroll_forecast(headcount_plan: list, avg_monthly_cost, raise_pct=0.0, raise_month=None):
    out = []
    for i, hc in enumerate(headcount_plan, 1):
        c = D(str(avg_monthly_cost)) * (1 + (D(str(raise_pct)) if raise_month and i >= raise_month else D("0")))
        out.append(q2(c * D(str(hc))))
    return out


def capex_plan(items: list, depreciation_years_default=5):
    """items: [{name, cost, month, life_years?}] -> monthly capex and first-year depreciation (straight line, from month of spend)."""
    capex = [ZERO] * 12
    dep = [ZERO] * 12
    for it in items:
        c, mo = D(str(it["cost"])), it["month"]
        capex[mo - 1] += c
        life = D(str(it.get("life_years", depreciation_years_default)))
        for k in range(mo, 13):
            dep[k - 1] += c / life / 12
    return dict(capex=[q2(x) for x in capex], depreciation=[q2(x) for x in dep])


def cash_flow_forecast(opening_cash, receipts: list, payments: list):
    bal, out = D(str(opening_cash)), []
    for r, p in zip(receipts, payments):
        bal += D(str(r)) - D(str(p))
        out.append(q2(bal))
    low = min(out)
    return dict(closing=out, minimum=low, shortfall=q2(-low) if low < 0 else ZERO)


def working_capital_forecast(revenue_months: list, dso, dpo, dio, cogs_ratio):
    out = []
    for rev in revenue_months:
        r = D(str(rev))
        ar = r * 12 * D(str(dso)) / 365
        cogs = r * 12 * D(str(cogs_ratio))
        out.append(dict(ar=q2(ar), inventory=q2(cogs * D(str(dio)) / 365), ap=q2(cogs * D(str(dpo)) / 365)))
        out[-1]["nwc"] = q2(out[-1]["ar"] + out[-1]["inventory"] - out[-1]["ap"])
    return out


def add_variance_note(session, version_id, account_code, explanation, author, month=None, tenant="default"):
    n = t.VarianceNote(version_id=version_id, account_code=account_code, month=month, explanation=explanation, author=author, tenant_id=tenant)
    session.add(n)
    session.flush()
    return n
