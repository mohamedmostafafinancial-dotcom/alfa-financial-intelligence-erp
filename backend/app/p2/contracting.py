"""Advanced contracting: BOQ, tender costing, contract budget, IPC, retention, variations, claims,
WIP, IFRS 15 project revenue (cost-to-cost), cost-to-complete, EAC and project cash flow."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select, type_coerce

from .. import models as m
from ..db import Money
from . import models as p
from .core import D, ZERO, q2
from .modeling import assumptions

m.Money = Money
VAT = D("0.15")


def boq(session, project_code):
    rows, direct, price, executed_val, cost_exec = [], ZERO, ZERO, ZERO, ZERO
    for b in session.execute(select(p.BoqItem).where(p.BoqItem.project_code == project_code).order_by(p.BoqItem.item_no)).scalars():
        unit_price = q2(D(b.unit_cost) * (D("1") + D(str(b.markup_pct)) / D("100")))
        d_cost = q2(D(b.unit_cost) * D(str(b.qty)))
        amount = q2(unit_price * D(str(b.qty)))
        ev = q2(unit_price * D(str(b.executed_qty)))
        direct += d_cost; price += amount; executed_val += ev; cost_exec += D(b.actual_cost_to_date or 0)
        budget_for_exec = q2(D(b.unit_cost) * D(str(b.executed_qty)))
        rows.append(dict(item=b.item_no, description=b.description, unit=b.unit, qty=b.qty, unit_cost=D(b.unit_cost),
                         unit_price=unit_price, amount=amount, executed_qty=b.executed_qty, executed_value=ev,
                         actual_cost=D(b.actual_cost_to_date or 0), cost_variance=budget_for_exec - D(b.actual_cost_to_date or 0)))
    return dict(rows=rows, direct_cost=direct, boq_value=price, margin=price - direct,
                margin_pct=float((price - direct) / price) if price else 0.0, executed_value=executed_val,
                pct_complete_value=float(executed_val / price) if price else 0.0, actual_cost=cost_exec)


TENDER_DEFAULTS = {"site_overhead_pct": 0.06, "head_office_pct": 0.04, "contingency_pct": 0.03,
                   "bond_insurance_pct": 0.012, "profit_pct": 0.08, "vat_pct": 0.15}


def tender_costing(session, project_code):
    b = boq(session, project_code)
    t = dict(TENDER_DEFAULTS)
    t.update({r.key: r.value for r in session.execute(select(p.ModelAssumption).where(p.ModelAssumption.model == "tender")).scalars()})
    direct = b["direct_cost"]
    site = q2(direct * D(str(t["site_overhead_pct"])))
    ho = q2(direct * D(str(t["head_office_pct"])))
    cont = q2((direct + site) * D(str(t["contingency_pct"])))
    bond = q2((direct + site + ho + cont) * D(str(t["bond_insurance_pct"])))
    total_cost = direct + site + ho + cont + bond
    profit = q2(total_cost * D(str(t["profit_pct"])))
    bid = total_cost + profit
    return dict(direct=direct, site_overhead=site, head_office=ho, contingency=cont, bond_insurance=bond,
                total_cost=total_cost, profit=profit, bid_price_ex_vat=bid, vat=q2(bid * D(str(t["vat_pct"]))),
                bid_price_inc_vat=bid + q2(bid * D(str(t["vat_pct"]))), boq_value=b["boq_value"],
                gap_to_boq=bid - b["boq_value"], assumptions=t)


def _project(session, code):
    pr = session.execute(select(m.Project).where(m.Project.code == code)).scalars().first()
    if not pr:
        raise ValueError(f"Unknown project {code}")
    return pr


def ledger_cost_billed(session, pr):
    cost = D(session.execute(select(type_coerce(func.coalesce(func.sum(m.JournalLine.debit - m.JournalLine.credit), 0), Money))
                             .join(m.JournalEntry).join(m.Account, m.Account.id == m.JournalLine.account_id)
                             .where(m.JournalEntry.status == "POSTED", m.JournalLine.project_id == pr.id,
                                    m.Account.type == "COST_OF_REVENUE")).scalar())
    docs = session.execute(select(m.Document).where(m.Document.project_id == pr.id,
                           m.Document.kind.in_(["AR_INV", "AR_CN"]), m.Document.status == "POSTED")).scalars().all()
    billed = sum((D(d.net) if d.kind == "AR_INV" else -D(d.net) for d in docs), ZERO)
    return D(pr.prior_cost or 0) + cost, D(pr.prior_invoiced or 0) + billed


def variations(session, code):
    vos = session.execute(select(p.VariationOrder).where(p.VariationOrder.project_code == code)).scalars().all()
    appr = [v for v in vos if v.status == "APPROVED"]
    pend = [v for v in vos if v.status == "PENDING"]
    return dict(approved_value=sum((D(v.value) for v in appr), ZERO), approved_cost=sum((D(v.cost) for v in appr), ZERO),
                pending_value=sum((D(v.value) for v in pend), ZERO), pending_cost=sum((D(v.cost) for v in pend), ZERO),
                rows=[dict(no=v.no, description=v.description, value=D(v.value), cost=D(v.cost), status=v.status) for v in vos])


def claims(session, code):
    cl = session.execute(select(p.Claim).where(p.Claim.project_code == code)).scalars().all()
    # IFRS 15.56: include claims in the transaction price only to the extent it is highly probable (>= 0.75)
    included = sum((D(c.amount) for c in cl if c.probability >= 0.75), ZERO)
    return dict(total=sum((D(c.amount) for c in cl), ZERO), probability_weighted=sum((q2(D(c.amount) * D(str(c.probability))) for c in cl), ZERO),
                included_in_price=included, rows=[dict(no=c.no, description=c.description, amount=D(c.amount),
                                                       probability=c.probability, status=c.status) for c in cl])


def project_financials(session, code):
    """Contract budget, EAC, cost-to-cost % complete, revenue earned, WIP and onerous-contract test."""
    pr = _project(session, code)
    v, cl = variations(session, code), claims(session, code)
    revised_value = D(pr.contract_value) + v["approved_value"] + cl["included_in_price"]
    revised_budget = D(pr.budget_cost) + v["approved_cost"]
    cost_to_date, billed = ledger_cost_billed(session, pr)
    fc = session.execute(select(p.ProjectCostForecast).where(p.ProjectCostForecast.project_code == code)).scalars().first()
    ctc = D(fc.cost_to_complete) if fc else D(pr.cost_to_complete or 0)
    eac = cost_to_date + ctc
    poc = float(cost_to_date / eac) if eac else 0.0
    earned = q2(revised_value * D(str(poc)))
    net = earned - billed  # >0 contract asset (unbilled), <0 contract liability
    expected_margin = revised_value - eac
    loss_provision = -expected_margin if expected_margin < 0 else ZERO
    retention = q2(billed * D(str(pr.retention_pct or 0)) / D("100")) if pr.retention_pct and pr.retention_pct < 1 else \
        q2(billed * D(str(pr.retention_pct or 0)) / D("100"))
    return dict(code=pr.code, name_en=pr.name_en, name_ar=pr.name_ar, contract_value=D(pr.contract_value),
                approved_vos=v["approved_value"], claims_included=cl["included_in_price"], revised_value=revised_value,
                original_budget=D(pr.budget_cost), revised_budget=revised_budget, cost_to_date=cost_to_date,
                cost_to_complete=ctc, eac=eac, eac_vs_budget=eac - revised_budget, pct_complete=poc, revenue_earned=earned,
                billed=billed, contract_asset=max(net, ZERO), contract_liability=max(-net, ZERO),
                expected_margin=expected_margin, expected_margin_pct=float(expected_margin / revised_value) if revised_value else 0.0,
                onerous_loss_provision=loss_provision, retention_held=retention, retention_pct=pr.retention_pct or 0.0)


def ipc_schedule(session, code):
    prev = ZERO
    out = []
    for i in session.execute(select(p.Ipc).where(p.Ipc.project_code == code).order_by(p.Ipc.no)).scalars():
        cum = D(i.cumulative_work_done)
        gross_this = cum - prev
        retention = q2(gross_this * D(str(i.retention_pct)) / D("100"))
        recovery = q2(gross_this * D(str(i.advance_recovery_pct)) / D("100"))
        net_ex = gross_this - retention - recovery
        vat = q2(net_ex * VAT)
        out.append(dict(no=i.no, date=i.date, cumulative=cum, previous=prev, this_period=gross_this, retention=retention,
                        advance_recovery=recovery, net_before_vat=net_ex, vat=vat, net_payable=net_ex + vat, status=i.status))
        prev = cum
    return dict(rows=out, total_gross=prev, total_retention=sum((r["retention"] for r in out), ZERO),
                total_recovery=sum((r["advance_recovery"] for r in out), ZERO),
                total_net=sum((r["net_payable"] for r in out), ZERO))


def project_cashflow(session, code, start: date = date(2026, 1, 1), months=12):
    f = project_financials(session, code)
    fc = session.execute(select(p.ProjectCostForecast).where(p.ProjectCostForecast.project_code == code)).scalars().first()
    n = max(1, fc.months_remaining if fc else 6)
    delay_m = round((fc.payment_delay_days if fc else 60) / 30)
    remaining_rev = max(ZERO, f["revised_value"] - f["billed"])
    remaining_cost = f["cost_to_complete"]
    ret = D(str(f["retention_pct"])) / D("100")
    rows, cum = [], ZERO
    inflow_q = defaultdict(lambda: ZERO)
    for k in range(n):
        gross = remaining_rev / n
        inflow_q[k + delay_m] += gross * (D("1") - ret) * (D("1") + VAT)
    for k in range(months):
        mon = date(start.year + (start.month - 1 + k) // 12, (start.month - 1 + k) % 12 + 1, 1)
        cost = remaining_cost / n if k < n else ZERO
        paid = cost * D("1.15") if k >= 1 else ZERO  # supplier payments lag one month and include VAT
        recv = inflow_q.get(k, ZERO)
        net = recv - paid
        cum += net
        rows.append(dict(month=mon, billing=(remaining_rev / n if k < n else ZERO), cost=cost, receipts=recv, payments=paid, net=net, cumulative=cum))
    return dict(rows=rows, peak_funding=min(r["cumulative"] for r in rows), retention_to_collect=remaining_rev * ret)


def portfolio(session):
    rows = []
    for pr in session.execute(select(m.Project).order_by(m.Project.code)).scalars():
        if pr.activity in ("CONTRACTING",) or session.execute(select(p.BoqItem).where(p.BoqItem.project_code == pr.code)).first() \
                or session.execute(select(p.ProjectCostForecast).where(p.ProjectCostForecast.project_code == pr.code)).first():
            rows.append(project_financials(session, pr.code))
    return rows
