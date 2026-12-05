"""Catering and Hajj financial control: unit costs, contract margin and seasonal profitability."""
from collections import defaultdict

from sqlalchemy import select

from . import models as p
from .core import D, ZERO, q2

CATS = ["FOOD", "LABOR", "OVERHEAD", "PROCUREMENT", "TRANSPORT"]


def contract_economics(session):
    rows = []
    costs = defaultdict(lambda: defaultdict(lambda: ZERO))
    for c in session.execute(select(p.CateringLine)).scalars():
        costs[(c.contract, c.season)][c.category] += D(c.amount)
    for k in session.execute(select(p.CateringContract).order_by(p.CateringContract.season, p.CateringContract.code)).scalars():
        cs = costs[(k.code, k.season)]
        total = sum(cs.values(), ZERO)
        meals = D(str(k.meals_served))
        revenue = q2(meals * D(k.price_per_meal)) if D(k.price_per_meal) else q2(D(str(k.pilgrims)) * D(k.price_per_pilgrim))
        waste_ratio = D(str(k.meals_wasted)) / (meals + D(str(k.meals_wasted))) if meals else ZERO
        waste_cost = q2(cs["FOOD"] * waste_ratio)
        rows.append(dict(
            code=k.code, name_en=k.name_en, name_ar=k.name_ar, season=k.season, kind=k.kind, meals=k.meals_served,
            pilgrims=k.pilgrims, revenue=revenue, food=cs["FOOD"], labor=cs["LABOR"], overhead=cs["OVERHEAD"],
            procurement=cs["PROCUREMENT"], transport=cs["TRANSPORT"], total_cost=total,
            cost_per_meal=q2(total / meals) if meals else ZERO,
            cost_per_pilgrim=q2(total / D(str(k.pilgrims))) if k.pilgrims else None,
            food_cost_pct=float(cs["FOOD"] / revenue) if revenue else 0.0, labor_cost_pct=float(cs["LABOR"] / revenue) if revenue else 0.0,
            waste_pct=float(waste_ratio), waste_cost=waste_cost, margin=revenue - total,
            margin_pct=float((revenue - total) / revenue) if revenue else 0.0,
            procurement_per_meal=q2(cs["PROCUREMENT"] / meals) if meals else ZERO,
            transport_per_meal=q2(cs["TRANSPORT"] / meals) if meals else ZERO))
    return rows


def seasonal(session):
    agg = defaultdict(lambda: dict(revenue=ZERO, cost=ZERO, meals=0.0, pilgrims=0.0))
    for r in contract_economics(session):
        a = agg[r["season"]]
        a["revenue"] += r["revenue"]; a["cost"] += r["total_cost"]; a["meals"] += r["meals"]; a["pilgrims"] += r["pilgrims"] or 0
    out = []
    for s, a in sorted(agg.items()):
        out.append(dict(season=s, revenue=a["revenue"], cost=a["cost"], margin=a["revenue"] - a["cost"],
                        margin_pct=float((a["revenue"] - a["cost"]) / a["revenue"]) if a["revenue"] else 0.0,
                        meals=a["meals"], pilgrims=a["pilgrims"],
                        cost_per_meal=q2(a["cost"] / D(str(a["meals"]))) if a["meals"] else ZERO))
    return out
