"""Module I: business valuation. Inputs are labelled ASSUMPTION or HISTORICAL in every result so
reports never present a forecast as an actual. Pure Decimal/float functions, no I/O."""
from decimal import Decimal

D = Decimal


def capm(rf, beta, erp, size_premium=0.0, country_premium=0.0):
    return rf + beta * erp + size_premium + country_premium


def wacc(equity_value, debt_value, cost_equity, pre_tax_cost_debt, tax_rate):
    v = equity_value + debt_value
    if v <= 0:
        raise ValueError("capital must be positive")
    return equity_value / v * cost_equity + debt_value / v * pre_tax_cost_debt * (1 - tax_rate)


def relever_beta(unlevered_beta, debt, equity, tax_rate):
    return unlevered_beta * (1 + (1 - tax_rate) * debt / equity)


def unlever_beta(levered_beta, debt, equity, tax_rate):
    return levered_beta / (1 + (1 - tax_rate) * debt / equity)


def fcff(ebit, tax_rate, depreciation, capex, delta_nwc):
    return ebit * (1 - tax_rate) + depreciation - capex - delta_nwc


def fcfe(net_income, depreciation, capex, delta_nwc, net_borrowing):
    return net_income + depreciation - capex - delta_nwc + net_borrowing


def terminal_value_gordon(last_cf, rate, g):
    if rate <= g:
        raise ValueError("discount rate must exceed terminal growth")
    return last_cf * (1 + g) / (rate - g)


def terminal_value_exit_multiple(last_metric, multiple):
    return last_metric * multiple


def present_value(cfs, rate, mid_year=False):
    return sum(cf / (1 + rate) ** (i + (0.5 if mid_year else 1)) for i, cf in enumerate(cfs))


def dcf(cfs, discount_rate, terminal_growth=None, exit_multiple_metric=None, exit_multiple=None, mid_year=False):
    pv = present_value(cfs, discount_rate, mid_year)
    n = len(cfs)
    if terminal_growth is not None:
        tv = terminal_value_gordon(cfs[-1], discount_rate, terminal_growth)
    elif exit_multiple is not None:
        tv = terminal_value_exit_multiple(exit_multiple_metric, exit_multiple)
    else:
        raise ValueError("terminal value method required")
    pv_tv = tv / (1 + discount_rate) ** (n - (0.5 if mid_year and terminal_growth is not None else 0))
    return dict(pv_cash_flows=pv, terminal_value=tv, pv_terminal_value=pv_tv, value=pv + pv_tv,
                tv_share=pv_tv / (pv + pv_tv))


def ev_to_equity(enterprise_value, debt, cash, minorities=0.0, preferred=0.0, other_adjustments=0.0):
    net_debt = debt - cash
    return dict(enterprise_value=enterprise_value, net_debt=net_debt,
                equity_value=enterprise_value - net_debt - minorities - preferred + other_adjustments)


def comparables(target_metrics: dict, peers: list, multiples=("ev_ebitda", "ev_revenue", "pe")):
    """peers: [{name, ev, ebitda, revenue, net_income, market_cap}] (market data are ASSUMPTION inputs)
    -> median and mean multiple, implied EV (or equity for P/E) from target metrics."""
    import statistics
    out = {}
    for mult in multiples:
        vals = []
        for p in peers:
            try:
                if mult == "ev_ebitda": vals.append(p["ev"] / p["ebitda"])
                elif mult == "ev_revenue": vals.append(p["ev"] / p["revenue"])
                elif mult == "pe": vals.append(p["market_cap"] / p["net_income"])
            except (ZeroDivisionError, KeyError):
                continue
        if not vals:
            continue
        med = statistics.median(vals)
        base = {"ev_ebitda": target_metrics.get("ebitda"), "ev_revenue": target_metrics.get("revenue"), "pe": target_metrics.get("net_income")}[mult]
        out[mult] = dict(median=med, mean=statistics.mean(vals), low=min(vals), high=max(vals), n=len(vals),
                         implied=med * base if base is not None else None,
                         implied_kind="equity" if mult == "pe" else "enterprise")
    return out


def precedent_transactions(deals: list, target_metrics: dict):
    """deals: [{name, ev, ebitda, revenue}] -> implied EV via median EV/EBITDA (control premium is inside the deal multiples)."""
    import statistics
    m = [d["ev"] / d["ebitda"] for d in deals if d.get("ebitda")]
    if not m:
        raise ValueError("no usable deals")
    med = statistics.median(m)
    return dict(median_ev_ebitda=med, implied_ev=med * target_metrics["ebitda"], n=len(m))


def sensitivity_wacc_growth(cfs, waccs: list, growths: list, net_debt=0.0):
    """Equity value grid: rows = WACC, columns = terminal growth. Cells where WACC <= g are None."""
    grid = []
    for w in waccs:
        row = []
        for g in growths:
            if w <= g:
                row.append(None)
            else:
                row.append(dcf(cfs, w, terminal_growth=g)["value"] - net_debt)
        grid.append(row)
    return dict(waccs=waccs, growths=growths, equity_value=grid)


def scenario_valuation(scenarios: dict, discount_rate, terminal_growth, net_debt=0.0, weights: dict = None):
    """scenarios: {name: [cash flows]} -> equity value per scenario and probability-weighted value."""
    res = {k: dcf(v, discount_rate, terminal_growth=terminal_growth)["value"] - net_debt for k, v in scenarios.items()}
    w = weights or {k: 1 / len(scenarios) for k in scenarios}
    if abs(sum(w.values()) - 1) > 1e-9:
        raise ValueError("scenario weights must sum to 1")
    return dict(by_scenario=res, weighted=sum(res[k] * w[k] for k in res), weights=w)


def label_inputs(historical: dict, assumptions: dict):
    """Keeps the two classes explicit for reports."""
    return dict(historical=dict(source="HISTORICAL (ledger)", values=historical),
                assumptions=dict(source="ASSUMPTION (user input, not an actual result)", values=assumptions))
