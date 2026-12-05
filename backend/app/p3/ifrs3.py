"""Module G additions: IAS 16 revaluation model, IFRS 9 configurable ECL, IAS 2 NRV, IAS 21 helpers,
IAS 7 indirect cash flow, IAS 10 events, versioned accounting policy with maker/reviewer.
Pure functions plus journal builders that post through accounting.create_entry (balanced by construction)."""
import json
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select

from ..accounting import audit as audit_log, create_entry, post_entry, submit_entry, approve_entry
from . import models as t

D = Decimal
ZERO = D("0.00")


def q2(x):
    return D(str(x)).quantize(D("0.01"), rounding=ROUND_HALF_UP)


class IfrsError(Exception):
    pass


# ---- IAS 16 revaluation model (IAS 16.31-42) -----------------------------------------------------------
def revalue(carrying, fair_value, existing_surplus=0, prior_pl_loss=0):
    """Increase: OCI surplus, except it reverses earlier P&L revaluation losses first. Decrease: first
    against the existing revaluation surplus of the SAME asset, the excess to P&L."""
    c, f = D(str(carrying)), D(str(fair_value))
    surplus, prior = D(str(existing_surplus)), D(str(prior_pl_loss))
    if f >= c:
        inc = f - c
        reversal = min(inc, prior)
        return dict(reversal_to_pl=q2(reversal), surplus_to_oci=q2(inc - reversal), loss_to_pl=ZERO, new_carrying=q2(f))
    dec = c - f
    from_surplus = min(dec, surplus)
    return dict(reversal_to_pl=ZERO, surplus_to_oci=q2(-from_surplus), loss_to_pl=q2(dec - from_surplus), new_carrying=q2(f))


def revaluation_journal(session, asset_id, as_of: date, fair_value, user, cost_acct="1501", accum_acct="1551",
                        surplus_acct="3192", gain_acct="7193", loss_acct="6196"):
    """Elimination-method journal for one asset: accumulated depreciation eliminated against cost, then cost
    restated to fair value. Accounts are parameters; the accounts must exist in the chart."""
    from .. import models as m
    a = session.get(m.FixedAsset, asset_id)
    accum = sum((D(x) for x in session.execute(select(m.DepreciationLine.amount).where(m.DepreciationLine.asset_id == a.id,
                (m.DepreciationLine.year * 100 + m.DepreciationLine.month) <= as_of.year * 100 + as_of.month)).scalars()), ZERO) + D(a.opening_accum or 0)
    carrying = D(a.cost) - accum
    prior = sum((D(r.loss_to_pl) for r in session.execute(select(t.Revaluation).where(t.Revaluation.asset_id == asset_id)).scalars()), ZERO) \
        - sum((D(r.reversal_to_pl) for r in session.execute(select(t.Revaluation).where(t.Revaluation.asset_id == asset_id)).scalars()), ZERO)
    surplus = sum((D(r.surplus_to_oci) for r in session.execute(select(t.Revaluation).where(t.Revaluation.asset_id == asset_id)).scalars()), ZERO)
    r = revalue(carrying, fair_value, surplus, max(prior, ZERO))
    delta = D(str(fair_value)) - carrying
    lines = []
    if accum:
        lines.append(dict(account=accum_acct, debit=accum))
        lines.append(dict(account=cost_acct, credit=accum))
    if delta > 0:
        lines.append(dict(account=cost_acct, debit=delta))
    elif delta < 0:
        lines.append(dict(account=cost_acct, credit=-delta))
    if r["surplus_to_oci"] > 0:
        lines.append(dict(account=surplus_acct, credit=r["surplus_to_oci"]))
    elif r["surplus_to_oci"] < 0:
        lines.append(dict(account=surplus_acct, debit=-r["surplus_to_oci"]))
    if r["reversal_to_pl"] > 0:
        lines.append(dict(account=gain_acct, credit=r["reversal_to_pl"]))
    if r["loss_to_pl"] > 0:
        lines.append(dict(account=loss_acct, debit=r["loss_to_pl"]))
    e = create_entry(session, date=as_of, description="IAS 16 revaluation %s" % a.code if hasattr(a, "code") else "IAS 16 revaluation",
                     lines=lines, user=user, entry_type="ADJUSTING", source="IFRS", source_ref="IAS16-REV-%d" % asset_id)
    rec = t.Revaluation(asset_id=asset_id, date=as_of, carrying_before=q2(carrying), fair_value=q2(fair_value),
                        surplus_to_oci=r["surplus_to_oci"] if r["surplus_to_oci"] > 0 else ZERO,
                        loss_to_pl=r["loss_to_pl"], reversal_to_pl=r["reversal_to_pl"], entry_id=e.id)
    session.add(rec)
    session.flush()
    return dict(result=r, entry_ref=e.ref, record_id=rec.id)


def depreciation_after_revaluation(new_carrying, residual, remaining_life_years):
    if remaining_life_years <= 0:
        raise IfrsError("remaining life must be positive")
    return q2((D(str(new_carrying)) - D(str(residual))) / D(str(remaining_life_years)))


# ---- IFRS 9 ECL, configurable -------------------------------------------------------------------------
def ecl_matrix(exposures: dict, loss_rates: dict, forward_adj: float = 0.0):
    rows, total = [], ZERO
    for b, amt in exposures.items():
        rate = D(str(loss_rates[b])) + D(str(forward_adj))
        ecl = q2(D(str(amt)) * rate)
        total += ecl
        rows.append(dict(bucket=b, exposure=q2(amt), rate=rate, ecl=ecl))
    return dict(rows=rows, total=total)


def ecl_pd_lgd_ead(instruments: list, scenarios: list = None):
    """instruments: [{id, ead, pd12, pd_lifetime, lgd, stage, discount_rate?, remaining_years?}]. Stage 1 = 12-month PD,
    stage 2/3 = lifetime PD (stage 3 PD defaults to 1). Optional probability-weighted macro scenarios
    [{weight, pd_multiplier}] (weights must sum to 1). All parameters are caller-supplied assumptions."""
    scen = scenarios or [dict(weight=1.0, pd_multiplier=1.0)]
    if abs(sum(s["weight"] for s in scen) - 1) > 1e-9:
        raise IfrsError("scenario weights must sum to 1")
    rows, total = [], ZERO
    for i in instruments:
        stage = i["stage"]
        if stage not in (1, 2, 3):
            raise IfrsError("stage must be 1, 2 or 3")
        base_pd = i["pd12"] if stage == 1 else 1.0 if stage == 3 else i["pd_lifetime"]
        pd_w = sum(s["weight"] * min(base_pd * (s["pd_multiplier"] if stage != 3 else 1), 1.0) for s in scen)
        disc = (1 + i.get("discount_rate", 0.0)) ** (i.get("remaining_years", 0.0) if stage != 1 else 0.5) if i.get("discount_rate") else 1
        ecl = q2(D(str(i["ead"])) * D(str(pd_w)) * D(str(i["lgd"])) / D(str(disc)))
        total += ecl
        rows.append(dict(id=i["id"], stage=stage, ead=q2(i["ead"]), pd=pd_w, lgd=i["lgd"], ecl=ecl))
    return dict(rows=rows, total=total)


def stage_transfer(days_past_due, significant_increase_in_credit_risk=False, credit_impaired=False):
    """Rebuttable presumptions of IFRS 9.5.5.11 (30 days) and B5.5.37 (90 days): documented policy."""
    if credit_impaired or days_past_due > 90:
        return 3
    if significant_increase_in_credit_risk or days_past_due > 30:
        return 2
    return 1


def save_ecl_config(session, name, methodology, params: dict, tenant="default"):
    if methodology not in ("MATRIX", "PD_LGD_EAD"):
        raise IfrsError("methodology must be MATRIX or PD_LGD_EAD")
    row = session.execute(select(t.EclConfig).where(t.EclConfig.name == name, t.EclConfig.tenant_id == tenant)).scalars().first()
    if row:
        row.methodology, row.json_params = methodology, json.dumps(params)
    else:
        session.add(t.EclConfig(name=name, methodology=methodology, json_params=json.dumps(params), tenant_id=tenant))
    session.flush()


# ---- IAS 2, IAS 21, IAS 7, IAS 10 -----------------------------------------------------------------------------
def nrv_writedown(cost, estimated_selling_price, costs_to_complete_and_sell, existing_writedown=0):
    nrv = D(str(estimated_selling_price)) - D(str(costs_to_complete_and_sell))
    carrying_target = min(D(str(cost)), nrv)
    required = D(str(cost)) - carrying_target
    return dict(nrv=q2(nrv), required_writedown=q2(required), adjustment=q2(required - D(str(existing_writedown))))


def translate_monetary(fc_amount, rate_transaction, rate_closing):
    """IAS 21.23: monetary items at closing rate; difference to P&L."""
    fc = D(str(fc_amount))
    return dict(carrying=q2(fc * D(str(rate_transaction))), closing=q2(fc * D(str(rate_closing))),
                fx_difference=q2(fc * (D(str(rate_closing)) - D(str(rate_transaction)))))


def cash_flow_indirect(profit_before_tax, depreciation, finance_cost, delta_receivables, delta_inventory, delta_payables,
                       tax_paid, capex, disposal_proceeds, borrowings_raised, borrowings_repaid, dividends_paid,
                       interest_paid, opening_cash, closing_cash):
    """IAS 7 indirect method; the result checks closing - opening cash = net movement (reconciles flag)."""
    wc = -D(str(delta_receivables)) - D(str(delta_inventory)) + D(str(delta_payables))
    cfo = D(str(profit_before_tax)) + D(str(depreciation)) + D(str(finance_cost)) + wc - D(str(tax_paid)) - D(str(interest_paid))
    cfi = -D(str(capex)) + D(str(disposal_proceeds))
    cff = D(str(borrowings_raised)) - D(str(borrowings_repaid)) - D(str(dividends_paid))
    net = cfo + cfi + cff
    diff = D(str(closing_cash)) - D(str(opening_cash)) - net
    return dict(operating=q2(cfo), investing=q2(cfi), financing=q2(cff), net_change=q2(net), unexplained=q2(diff), reconciles=q2(diff) == 0)


def classify_event_after_period(event_date: date, reporting_date: date, authorised_date: date, provides_evidence_of_condition_at_period_end: bool):
    """IAS 10: adjusting vs non-adjusting; events after authorisation are outside scope."""
    if event_date <= reporting_date:
        return "NOT_AFTER_PERIOD"
    if event_date > authorised_date:
        return "AFTER_AUTHORISATION"
    return "ADJUSTING" if provides_evidence_of_condition_at_period_end else "NON_ADJUSTING"


# ---- versioned accounting policy ---------------------------------------------------------------------------------
def propose_policy(session, standard, key, value, effective_from, proposer, rationale, tenant="default"):
    last = session.execute(select(t.PolicyVersion).where(t.PolicyVersion.standard == standard, t.PolicyVersion.key == key,
                                                         t.PolicyVersion.tenant_id == tenant)
                           .order_by(t.PolicyVersion.version.desc())).scalars().first()
    p = t.PolicyVersion(standard=standard, key=key, value=str(value), version=(last.version + 1) if last else 1,
                        effective_from=effective_from, proposed_by=proposer, rationale=rationale, tenant_id=tenant)
    session.add(p)
    session.flush()
    audit_log(session, proposer, "POLICY_PROPOSED", "p3_policy", "%s.%s.v%d" % (standard, key, p.version))
    return p


def review_policy(session, policy_id, reviewer):
    p = session.get(t.PolicyVersion, policy_id)
    if reviewer == p.proposed_by:
        raise IfrsError("professional review must be by a different person than the proposer")
    p.approved_by = reviewer
    audit_log(session, reviewer, "POLICY_APPROVED", "p3_policy", policy_id)
    return p


def effective_policy(session, standard, key, on: date, tenant="default"):
    """Latest APPROVED version effective on the date; an unapproved version is never applied."""
    p = session.execute(select(t.PolicyVersion).where(t.PolicyVersion.standard == standard, t.PolicyVersion.key == key,
                                                      t.PolicyVersion.tenant_id == tenant, t.PolicyVersion.approved_by.isnot(None),
                                                      t.PolicyVersion.effective_from <= on)
                        .order_by(t.PolicyVersion.effective_from.desc(), t.PolicyVersion.version.desc())).scalars().first()
    return p.value if p else None
