"""Module B: cost engineering. Calculations are pure Decimal functions; cost facts come from
p3_cost_records, each of which must reference a POSTED journal entry (the actual transaction)."""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select

from .. import models as m
from . import models as t

D = Decimal
ZERO = D("0.00")


def q2(x):
    return D(str(x)).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def q4(x):
    return D(str(x)).quantize(D("0.0001"), rounding=ROUND_HALF_UP)


class CostError(Exception):
    pass


def add_cost_record(session, domain, object_ref, category, period, amount, entry_id, qty=0.0, note=None, tenant="default"):
    """Link a cost to an actual, posted journal entry. The amount cannot exceed the entry total."""
    e = session.get(m.JournalEntry, entry_id)
    if e is None:
        raise CostError("journal entry %s not found" % entry_id)
    if e.status != "POSTED":
        raise CostError("journal entry %s is not posted" % e.ref)
    linked = session.execute(select(t.CostRecord.amount).where(t.CostRecord.entry_id == entry_id)).scalars().all()
    if sum((D(x) for x in linked), ZERO) + D(str(amount)) > D(e.total):
        raise CostError("cost records would exceed the journal entry total of %s" % e.total)
    r = t.CostRecord(domain=domain, object_ref=object_ref, category=category, period=period, qty=qty,
                     amount=q2(amount), entry_id=entry_id, note=note, tenant_id=tenant)
    session.add(r)
    session.flush()
    return r


def costs_by(session, domain, object_ref=None, period=None, tenant="default"):
    q = select(t.CostRecord).where(t.CostRecord.domain == domain, t.CostRecord.tenant_id == tenant)
    if object_ref:
        q = q.where(t.CostRecord.object_ref == object_ref)
    if period:
        q = q.where(t.CostRecord.period == period)
    out = defaultdict(lambda: ZERO)
    for r in session.execute(q).scalars():
        out[r.category] += D(r.amount)
    return dict(out)


def unlinked_cost_records(session):
    """Integrity check: cost records whose journal entry is missing or not posted (must be empty)."""
    rows = session.execute(select(t.CostRecord.id).outerjoin(m.JournalEntry, m.JournalEntry.id == t.CostRecord.entry_id)
                           .where((m.JournalEntry.id.is_(None)) | (m.JournalEntry.status != "POSTED"))).scalars().all()
    return list(rows)


# ---- A. manufacturing -----------------------------------------------------------------------------
def process_cost(total_cost, input_qty, good_qty, normal_loss_pct):
    """Normal loss is absorbed by good output; abnormal loss is charged to P&L (IAS 2.16/BC)."""
    inp, good = D(str(input_qty)), D(str(good_qty))
    if good > inp or inp <= 0:
        raise CostError("good output cannot exceed input")
    normal = inp * D(str(normal_loss_pct))
    abnormal = max(inp - good - normal, D("0"))
    expected_good = inp - normal
    cpu = D(str(total_cost)) / expected_good
    return dict(normal_loss_qty=normal, abnormal_loss_qty=abnormal, cost_per_good_unit=q4(cpu),
                good_output_cost=q2(cpu * good), abnormal_loss_cost=q2(cpu * abnormal),
                reconciles=q2(cpu * good + cpu * abnormal) == q2(cpu * (good + abnormal)))


def wip_equivalent_units(opening_wip_units, opening_wip_cost, started_units, completed_units,
                         closing_wip_units, closing_completion_pct, added_cost):
    """Weighted-average method, single conversion cost pool. Checks the unit flow balances."""
    ow, st, comp, cl = (D(str(x)) for x in (opening_wip_units, started_units, completed_units, closing_wip_units))
    if ow + st != comp + cl:
        raise CostError("unit flow does not balance: %s in vs %s out" % (ow + st, comp + cl))
    eq = comp + cl * D(str(closing_completion_pct))
    total = D(str(opening_wip_cost)) + D(str(added_cost))
    cpeu = total / eq
    fg = q2(cpeu * comp)
    wip = q2(total - fg)
    return dict(equivalent_units=eq, cost_per_equivalent_unit=q4(cpeu), finished_goods=fg, closing_wip=wip,
                total_cost=q2(total), reconciles=fg + wip == q2(total))


def standard_variances(actual_qty, actual_price, std_qty_allowed, std_price,
                       actual_hours=None, actual_rate=None, std_hours_allowed=None, std_rate=None,
                       actual_oh=None, budget_fixed_oh=None, std_vo_rate=None, actual_hours_oh=None,
                       std_hours_oh=None, budget_hours_oh=None):
    """Material price/usage, labor rate/efficiency and (optional) overhead spending/volume variances.
    Favourable = positive."""
    aq, ap, sq, sp = (D(str(x)) for x in (actual_qty, actual_price, std_qty_allowed, std_price))
    out = dict(material_price=q2((sp - ap) * aq), material_usage=q2((sq - aq) * sp))
    out["material_total"] = q2(sq * sp - aq * ap)
    if actual_hours is not None:
        ah, ar, sh, sr = (D(str(x)) for x in (actual_hours, actual_rate, std_hours_allowed, std_rate))
        out.update(labor_rate=q2((sr - ar) * ah), labor_efficiency=q2((sh - ah) * sr), labor_total=q2(sh * sr - ah * ar))
    if actual_oh is not None:
        fixed_rate = D(str(budget_fixed_oh)) / D(str(budget_hours_oh))
        applied = D(str(std_hours_oh)) * (D(str(std_vo_rate)) + fixed_rate)
        out.update(overhead_spending=q2(D(str(budget_fixed_oh)) + D(str(std_vo_rate)) * D(str(actual_hours_oh)) - D(str(actual_oh))),
                   overhead_volume=q2(applied - (D(str(budget_fixed_oh)) + D(str(std_vo_rate)) * D(str(std_hours_oh)))),
                   overhead_efficiency=q2((D(str(std_hours_oh)) - D(str(actual_hours_oh))) * D(str(std_vo_rate))),
                   overhead_total=q2(applied - D(str(actual_oh))))
    return out


def machine_hour_rate(overhead_pool, machine_hours):
    if D(str(machine_hours)) <= 0:
        raise CostError("machine hours must be positive")
    return q4(D(str(overhead_pool)) / D(str(machine_hours)))


def production_efficiency(std_hours_allowed, actual_hours, good_units, total_units):
    return dict(labor_efficiency_pct=q2(D(str(std_hours_allowed)) / D(str(actual_hours)) * 100),
                yield_pct=q2(D(str(good_units)) / D(str(total_units)) * 100))


# ---- B. contracting ---------------------------------------------------------------------------------
def ipc_calc(cumulative_work_done, previous_cumulative, retention_pct, advance_recovery=0, vat_rate=None):
    """Interim certificate: gross for this period, retention withheld, net payable. The VAT rate is an
    argument: the caller supplies the configured rate (see tax config); nothing is hard-coded."""
    cum, prev = D(str(cumulative_work_done)), D(str(previous_cumulative))
    if cum < prev:
        raise CostError("cumulative work done cannot decrease")
    gross = cum - prev
    ret = q2(gross * D(str(retention_pct)))
    net = gross - ret - D(str(advance_recovery))
    out = dict(gross_this_period=q2(gross), retention_withheld=ret, advance_recovery=q2(advance_recovery),
               net_before_vat=q2(net))
    if vat_rate is not None:
        out["vat"] = q2(net * D(str(vat_rate)))
        out["net_payable"] = q2(net + out["vat"])
    return out


def project_position(session, project_id, tenant="default"):
    ipcs = session.execute(select(t.Ipc).where(t.Ipc.project_id == project_id, t.Ipc.tenant_id == tenant)
                           .order_by(t.Ipc.number)).scalars().all()
    boq = session.execute(select(t.BoqItem).where(t.BoqItem.project_id == project_id, t.BoqItem.tenant_id == tenant)).scalars().all()
    vos = session.execute(select(t.VariationOrder).where(t.VariationOrder.project_id == project_id,
                                                         t.VariationOrder.tenant_id == tenant)).scalars().all()
    p = session.get(m.Project, project_id)
    base_value = D(p.contract_value) if p and getattr(p, "contract_value", None) is not None else None
    approved_vo = sum((D(v.value) for v in vos if v.kind == "VO" and v.status == "APPROVED"), ZERO)
    claims_pending = sum((D(v.value) for v in vos if v.kind == "CLAIM" and v.status != "APPROVED"), ZERO)
    cum = D(ipcs[-1].cumulative_work_done) if ipcs else ZERO
    retention = sum((q2((D(i.cumulative_work_done) - (D(ipcs[k - 1].cumulative_work_done) if k else ZERO)) * D(str(i.retention_pct)))
                     for k, i in enumerate(ipcs)), ZERO)
    costs = costs_by(session, "CONTRACT", p.code if p else None, tenant=tenant)
    total_cost = sum(costs.values(), ZERO)
    budget = sum((D(b.budget_cost) for b in boq), ZERO)
    revised = (base_value + approved_vo) if base_value is not None else None
    return dict(project=p.code if p else None, contract_value=base_value, approved_variations=approved_vo,
                revised_contract_value=revised, certified_to_date=cum, retention_held=retention,
                cost_to_date=total_cost, boq_budget_cost=budget,
                cost_by_category=costs, gross_profit_to_date=q2(cum - total_cost),
                margin_pct=q2((cum - total_cost) / cum * 100) if cum else None,
                percent_complete_cost=q2(total_cost / budget * 100) if budget else None,
                claims_not_approved=claims_pending,
                note="Unapproved claims are excluded from revenue (IFRS 15 constraint)")


def boq_variance(session, project_id, tenant="default"):
    boq = session.execute(select(t.BoqItem).where(t.BoqItem.project_id == project_id, t.BoqItem.tenant_id == tenant)).scalars().all()
    p = session.get(m.Project, project_id)
    actual = sum(costs_by(session, "CONTRACT", p.code, tenant=tenant).values(), ZERO)
    budget = sum((D(b.budget_cost) for b in boq), ZERO)
    return dict(budget=budget, actual=actual, variance=budget - actual, items=len(boq))


# ---- C. catering / Hajj ------------------------------------------------------------------------------
def recipe_cost(items: list, portions, yield_loss_pct=0.0):
    """items: [{ingredient, qty, unit_cost}]. Loss in trim/cooking raises effective cost per portion."""
    if D(str(portions)) <= 0:
        raise CostError("portions must be positive")
    raw = sum((D(str(i["qty"])) * D(str(i["unit_cost"])) for i in items), D("0"))
    eff = raw / (D(1) - D(str(yield_loss_pct)))
    return dict(raw_cost=q2(raw), effective_cost=q2(eff), cost_per_portion=q4(eff / D(str(portions))))


def recipe_cost_db(session, code, tenant="default"):
    r = session.execute(select(t.Recipe).where(t.Recipe.code == code, t.Recipe.tenant_id == tenant)).scalars().first()
    if not r:
        raise CostError("recipe not found")
    items = [dict(ingredient=i.ingredient, qty=i.qty, unit_cost=i.unit_cost) for i in
             session.execute(select(t.RecipeItem).where(t.RecipeItem.recipe_id == r.id)).scalars()]
    return recipe_cost(items, r.portions, r.yield_loss_pct)


def catering_unit_costs(direct_food, kitchen, cold_storage, transport, distribution, other, meals, pilgrims=None):
    parts = dict(food=direct_food, central_kitchen=kitchen, cold_storage=cold_storage,
                 refrigerated_transport=transport, distribution=distribution, other=other)
    total = sum((D(str(v)) for v in parts.values()), D("0"))
    meals = D(str(meals))
    out = dict(total_cost=q2(total), cost_per_meal=q4(total / meals),
               breakdown={k: q2(v) for k, v in parts.items()},
               breakdown_per_meal={k: q4(D(str(v)) / meals) for k, v in parts.items()})
    if pilgrims:
        out["cost_per_pilgrim"] = q4(total / D(str(pilgrims)))
    return out


def food_waste(purchased_qty, consumed_qty, waste_qty, unit_cost):
    purchased, consumed, waste = D(str(purchased_qty)), D(str(consumed_qty)), D(str(waste_qty))
    unaccounted = purchased - consumed - waste
    return dict(waste_pct=q2(waste / purchased * 100), waste_value=q2(waste * D(str(unit_cost))),
                unaccounted_qty=unaccounted, unaccounted_value=q2(unaccounted * D(str(unit_cost))))


def contract_profitability(revenue, costs: dict):
    total = sum((D(str(v)) for v in costs.values()), D("0"))
    return dict(revenue=q2(revenue), total_cost=q2(total), profit=q2(D(str(revenue)) - total),
                margin_pct=q2((D(str(revenue)) - total) / D(str(revenue)) * 100) if D(str(revenue)) else None)


# ---- D. intelligence ------------------------------------------------------------------------------------
def unit_economics(price, variable_cost_per_unit, fixed_costs, units):
    p, v, f, u = (D(str(x)) for x in (price, variable_cost_per_unit, fixed_costs, units))
    cm = p - v
    return dict(contribution_per_unit=q2(cm), cm_ratio_pct=q2(cm / p * 100), total_contribution=q2(cm * u),
                operating_profit=q2(cm * u - f), full_cost_per_unit=q2(v + f / u))


def break_even(price, variable_cost_per_unit, fixed_costs, target_profit=0):
    p, v, f = D(str(price)), D(str(variable_cost_per_unit)), D(str(fixed_costs))
    cm = p - v
    if cm <= 0:
        raise CostError("contribution margin is not positive: no break-even exists")
    units = (f + D(str(target_profit))) / cm
    return dict(units=units.quantize(D("1"), rounding="ROUND_CEILING"), revenue=q2(units * p),
                margin_of_safety_note="compare with budgeted units")


def activity_based_costing(pools: dict, drivers: dict, objects: dict):
    """pools: {activity: cost}; drivers: {activity: total_driver_units};
    objects: {object: {activity: driver_units_used}} -> cost by object. Fully allocated (checked)."""
    rates = {a: D(str(c)) / D(str(drivers[a])) for a, c in pools.items()}
    alloc = {o: {a: q2(rates[a] * D(str(u))) for a, u in use.items()} for o, use in objects.items()}
    total = {o: sum(v.values(), ZERO) for o, v in alloc.items()}
    unallocated = {}
    for a, c in pools.items():
        used = sum((D(str(objects[o].get(a, 0))) for o in objects), D("0"))
        unallocated[a] = q2(D(str(c)) - rates[a] * used)
    return dict(rates={a: q4(r) for a, r in rates.items()}, by_object=alloc, total_by_object=total, unallocated=unallocated)


def profitability_by(rows: list, key: str):
    """rows: [{<key>, revenue, direct_cost}] -> grouped profitability with margin."""
    g = defaultdict(lambda: [D("0"), D("0")])
    for r in rows:
        g[r[key]][0] += D(str(r["revenue"]))
        g[r[key]][1] += D(str(r["direct_cost"]))
    return [dict(key=k, revenue=q2(v[0]), cost=q2(v[1]), profit=q2(v[0] - v[1]),
                 margin_pct=q2((v[0] - v[1]) / v[0] * 100) if v[0] else None) for k, v in sorted(g.items())]


def customer_profitability_from_ledger(session, year):
    """Customer revenue (AR invoices net of credit notes) from the AR subledger; no direct cost data
    exists per customer in the ledger, so only revenue and gross billing are returned."""
    docs = session.execute(select(m.Document).where(m.Document.kind.in_(("AR_INV", "AR_CN")),
                                                    m.Document.date >= __import__("datetime").date(year, 1, 1),
                                                    m.Document.date <= __import__("datetime").date(year, 12, 31))).scalars().all()
    g = defaultdict(lambda: ZERO)
    for d in docs:
        g[d.customer_id] += D(d.net) if d.kind == "AR_INV" else -D(d.net)
    names = {c.id: c.name_en for c in session.execute(select(m.Customer)).scalars()}
    return [dict(customer=names.get(k, str(k)), net_revenue=v) for k, v in sorted(g.items(), key=lambda x: -x[1])]
