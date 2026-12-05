"""v2.1.0 engine tests: pure calculation modules, no database."""
from datetime import date
from decimal import Decimal as D

import pytest

from app.p3 import audit, costing, fpa, ifrs3, kpi, valuation, control, tax


# ---- A audit
def test_materiality_and_pm():
    r = audit.materiality("PBT", 1_000_000)
    assert r["overall"] == D("50000.00") and r["performance"] == D("37500.00") and r["trivial"] == D("2500.00")
    with pytest.raises(ValueError):
        audit.materiality("PBT", -1)
    with pytest.raises(ValueError):
        audit.materiality("PBT", 100, pct=0.5)


def test_mus_sampling_reproducible_and_large_items_selected():
    items = [dict(id=i, value=1000) for i in range(1, 101)] + [dict(id=999, value=500000)]
    n = audit.mus_sample_size(600000, 60000, 95)
    assert n == 30
    a, b = audit.mus_select(items, n, seed=7), audit.mus_select(items, n, seed=7)
    assert a == b and 999 in a["selected"]
    ev = audit.evaluate_mus([(1000, 900)], a["interval"], 600000, 60000)
    assert ev["conclusion"] == "ACCEPT"


def test_risk_assessment_levels():
    r = audit.risk_assessment([dict(area="Revenue", inherent="high", control="high"), dict(area="Cash", inherent="low", control="low")])
    assert r[0]["residual"] == "HIGH" and r[1]["residual"] == "LOW"


# ---- B costing
def test_process_cost_normal_and_abnormal_loss():
    r = costing.process_cost(9000, 1000, 850, 0.10)
    assert r["normal_loss_qty"] == D("100") and r["abnormal_loss_qty"] == D("50")
    assert r["cost_per_good_unit"] == D("10.0000")
    assert r["good_output_cost"] == D("8500.00") and r["abnormal_loss_cost"] == D("500.00")
    assert r["good_output_cost"] + r["abnormal_loss_cost"] == D("9000.00")


def test_wip_unit_flow_must_balance():
    r = costing.wip_equivalent_units(100, 5000, 900, 800, 200, 0.5, 45000)
    assert r["reconciles"] and r["finished_goods"] + r["closing_wip"] == D("50000.00")
    with pytest.raises(costing.CostError):
        costing.wip_equivalent_units(100, 0, 900, 700, 200, 0.5, 1)


def test_standard_variances_sum_to_total():
    v = costing.standard_variances(1100, 2.1, 1000, 2.0, 520, 11, 500, 10)
    assert v["material_price"] + v["material_usage"] == v["material_total"]
    assert v["labor_rate"] + v["labor_efficiency"] == v["labor_total"]
    assert v["material_price"] == D("-110.00") and v["material_usage"] == D("-200.00")


def test_ipc_retention_and_vat():
    r = costing.ipc_calc(1_500_000, 1_000_000, 0.10, advance_recovery=25_000, vat_rate="0.15")
    assert r["gross_this_period"] == D("500000.00") and r["retention_withheld"] == D("50000.00")
    assert r["net_before_vat"] == D("425000.00") and r["net_payable"] == D("488750.00")
    with pytest.raises(costing.CostError):
        costing.ipc_calc(900, 1000, 0.1)


def test_catering_costs_and_recipe():
    rc = costing.recipe_cost([dict(ingredient="rice", qty=10, unit_cost=4), dict(ingredient="chicken", qty=20, unit_cost=12)], 100, 0.10)
    assert rc["raw_cost"] == D("280.00") and rc["cost_per_portion"] == D("3.1111")
    u = costing.catering_unit_costs(50000, 10000, 3000, 2000, 5000, 0, 20000, pilgrims=1000)
    assert u["cost_per_meal"] == D("3.5000") and u["cost_per_pilgrim"] == D("70.0000")
    w = costing.food_waste(1000, 900, 60, 5)
    assert w["unaccounted_qty"] == D("40") and w["waste_pct"] == D("6.00")


def test_break_even_abc_unit_economics():
    assert costing.break_even(100, 60, 40000)["units"] == D("1000")
    with pytest.raises(costing.CostError):
        costing.break_even(50, 60, 1)
    abc = costing.activity_based_costing({"setup": 10000, "inspect": 6000}, {"setup": 100, "inspect": 300},
                                         {"A": {"setup": 60, "inspect": 100}, "B": {"setup": 40, "inspect": 200}})
    assert abc["total_by_object"]["A"] == D("8000.00") and abc["total_by_object"]["B"] == D("8000.00")
    assert all(v == 0 for v in abc["unallocated"].values())
    ue = costing.unit_economics(100, 60, 40000, 1500)
    assert ue["operating_profit"] == D("20000.00")


# ---- D control
def test_fifo_vs_weighted_average():
    mv = [dict(date=date(2025, 1, 1), qty=100, value=1000), dict(date=date(2025, 2, 1), qty=100, value=1500),
          dict(date=date(2025, 3, 1), qty=-150, value=0)]
    f = control.fifo_valuation(mv)
    assert f["cogs"] == D("1750.00") and f["value"] == D("750.00") and f["qty"] == D("50")
    w = control.weighted_average_valuation(mv)
    assert w["cogs"] == D("1875.00") and w["value"] == D("625.00")
    assert f["cogs"] + f["value"] == w["cogs"] + w["value"] == D("2500.00")
    with pytest.raises(control.ControlError):
        control.fifo_valuation(mv + [dict(date=date(2025, 4, 1), qty=-500, value=0)])


def test_inventory_aging_and_turnover_and_working_capital():
    f = control.fifo_valuation([dict(date=date(2024, 1, 1), qty=10, value=100), dict(date=date(2025, 11, 1), qty=10, value=100)])
    ag = control.inventory_aging(f["layers"], date(2025, 12, 31))
    assert [a["status"] for a in ag] == ["OBSOLETE", "ACTIVE"]
    assert control.inventory_turnover(1200, 100, 100)["turnover"] == D("12.00")
    wc = control.working_capital(ar=300, inventory=200, ap=100, revenue=3650, cogs=2920, current_assets=700, current_liabilities=350, cash=200)
    assert wc["dso"] == D("30.00") and wc["dio"] == D("25.00") and wc["dpo"] == D("12.50") and wc["ccc"] == D("42.50")


def test_dso_dpo():
    assert control.dso(100, 1000, 365) == D("36.50")
    with pytest.raises(control.ControlError):
        control.dpo(1, 0, 365)


# ---- E fpa
def test_variance_materiality_and_favourability():
    r = fpa.variance({"rev": 1100, "cost": 700}, {"rev": 1000, "cost": 600}, {"rev": True, "cost": False}, 0.05)
    rows = {x["key"]: x for x in r["rows"]}
    assert rows["rev"]["favourable"] is True and rows["cost"]["favourable"] is False
    assert r["profit_impact_of_material"] == D("0.00")      # +100 revenue, +100 cost
    assert r["material_count"] == 2


def test_rolling_forecast_and_cash_forecast():
    f = fpa.rolling_forecast([110, 110], [100] * 12)
    assert f[:2] == [D("110.00")] * 2 and f[2] == D("110.00") and len(f) == 12
    cf = fpa.cash_flow_forecast(100, [50, 50, 50], [80, 90, 100])
    assert cf["closing"] == [D("70.00"), D("30.00"), D("-20.00")] and cf["shortfall"] == D("20.00")


def test_scenarios_ordering():
    s = fpa.scenario_set(dict(revenue=1000, variable_cost=600, fixed_cost=200))
    assert s["BASE"]["operating_profit"] == D("200.00")
    assert s["OPTIMISTIC"]["operating_profit"] > s["BASE"]["operating_profit"] > s["PESSIMISTIC"]["operating_profit"]


# ---- G ifrs
def test_ias16_revaluation_rules():
    up = ifrs3.revalue(1000, 1300)
    assert up["surplus_to_oci"] == D("300.00") and up["loss_to_pl"] == 0
    down_after_up = ifrs3.revalue(1300, 1100, existing_surplus=300)
    assert down_after_up["surplus_to_oci"] == D("-200.00") and down_after_up["loss_to_pl"] == 0
    big_down = ifrs3.revalue(1300, 900, existing_surplus=300)
    assert big_down["loss_to_pl"] == D("100.00")
    reversal = ifrs3.revalue(900, 1200, existing_surplus=0, prior_pl_loss=100)
    assert reversal["reversal_to_pl"] == D("100.00") and reversal["surplus_to_oci"] == D("200.00")


def test_ecl_methods():
    m = ifrs3.ecl_matrix({"CURRENT": 1000, "1-30": 500}, {"CURRENT": 0.01, "1-30": 0.05})
    assert m["total"] == D("35.00")
    r = ifrs3.ecl_pd_lgd_ead([dict(id=1, ead=1000, pd12=0.02, pd_lifetime=0.10, lgd=0.5, stage=1),
                              dict(id=2, ead=1000, pd12=0.02, pd_lifetime=0.10, lgd=0.5, stage=2),
                              dict(id=3, ead=1000, pd12=0, pd_lifetime=0, lgd=0.5, stage=3)])
    assert [x["ecl"] for x in r["rows"]] == [D("10.00"), D("50.00"), D("500.00")]
    sc = ifrs3.ecl_pd_lgd_ead([dict(id=1, ead=1000, pd12=0.02, pd_lifetime=0.1, lgd=0.5, stage=1)],
                              [dict(weight=0.5, pd_multiplier=0.5), dict(weight=0.5, pd_multiplier=1.5)])
    assert sc["total"] == D("10.00")
    with pytest.raises(ifrs3.IfrsError):
        ifrs3.ecl_pd_lgd_ead([], [dict(weight=0.4, pd_multiplier=1)])
    assert ifrs3.stage_transfer(45) == 2 and ifrs3.stage_transfer(100) == 3 and ifrs3.stage_transfer(0) == 1


def test_nrv_fx_cashflow_events():
    assert ifrs3.nrv_writedown(100, 90, 15)["required_writedown"] == D("25.00")
    assert ifrs3.nrv_writedown(100, 150, 10)["required_writedown"] == D("0.00")
    fx = ifrs3.translate_monetary(1000, 3.75, 3.80)
    assert fx["fx_difference"] == D("50.00")
    cf = ifrs3.cash_flow_indirect(500, 100, 20, 50, 30, 40, 60, 200, 0, 300, 100, 50, 20, 1000, 1450)
    assert cf["reconciles"] and cf["net_change"] == D("450.00")
    assert ifrs3.cash_flow_indirect(500, 100, 20, 50, 30, 40, 60, 200, 0, 300, 100, 50, 20, 1000, 1500)["unexplained"] == D("50.00")
    d = date
    assert ifrs3.classify_event_after_period(d(2026, 2, 1), d(2025, 12, 31), d(2026, 3, 1), True) == "ADJUSTING"
    assert ifrs3.classify_event_after_period(d(2026, 2, 1), d(2025, 12, 31), d(2026, 3, 1), False) == "NON_ADJUSTING"
    assert ifrs3.classify_event_after_period(d(2026, 4, 1), d(2025, 12, 31), d(2026, 3, 1), True) == "AFTER_AUTHORISATION"


# ---- I valuation
def test_capm_wacc_dcf_consistency():
    ke = valuation.capm(0.04, 1.2, 0.06)
    assert abs(ke - 0.112) < 1e-12
    w = valuation.wacc(600, 400, ke, 0.06, 0.20)
    assert abs(w - (0.6 * 0.112 + 0.4 * 0.06 * 0.8)) < 1e-12
    cfs = [100, 110, 120, 130, 140]
    r = valuation.dcf(cfs, 0.10, terminal_growth=0.02)
    manual = sum(c / 1.1 ** (i + 1) for i, c in enumerate(cfs)) + (140 * 1.02 / 0.08) / 1.1 ** 5
    assert abs(r["value"] - manual) < 1e-6
    with pytest.raises(ValueError):
        valuation.dcf(cfs, 0.02, terminal_growth=0.03)


def test_sensitivity_grid_shape_and_monotonic():
    g = valuation.sensitivity_wacc_growth([100, 110, 120], [0.08, 0.10, 0.12], [0.01, 0.02, 0.03])
    rows = g["equity_value"]
    assert len(rows) == 3 and len(rows[0]) == 3
    assert rows[0][0] > rows[1][0] > rows[2][0]          # higher WACC -> lower value
    assert rows[1][2] > rows[1][1] > rows[1][0]          # higher growth -> higher value


def test_ev_to_equity_and_scenarios():
    e = valuation.ev_to_equity(1000, 300, 100, minorities=50)
    assert e["equity_value"] == 750
    s = valuation.scenario_valuation({"base": [100, 100], "up": [120, 120]}, 0.1, 0.02, weights={"base": 0.5, "up": 0.5})
    assert s["by_scenario"]["up"] > s["by_scenario"]["base"]
    with pytest.raises(ValueError):
        valuation.scenario_valuation({"a": [1]}, 0.1, 0.02, weights={"a": 0.5})
    c = valuation.comparables(dict(ebitda=100, revenue=500, net_income=50),
                              [dict(ev=800, ebitda=100, revenue=400, net_income=40, market_cap=500), dict(ev=1200, ebitda=100, revenue=600, net_income=60, market_cap=900)])
    assert c["ev_ebitda"]["median"] == 10 and c["ev_ebitda"]["implied"] == 1000


# ---- F KPI
def test_kpi_extended_methodology_and_health():
    f = dict(revenue=1000, direct_costs=600, gross_profit=400, opex=200, ebitda=200, depreciation=50, ebit=150, finance_cost=30, zakat_tax=12,
             net_profit=108, cash=100, receivables=200, inventory=100, prepaid=10, current_assets=410, total_assets=900, payables=150,
             current_liabilities=250, debt=300, equity=500)
    k = kpi.extended(f)
    assert round(k["ebit_margin_pct"]["value"], 2) == 15.0 and round(k["current_ratio"]["value"], 2) == 1.64
    assert k["net_debt"]["value"] == 200 and k["liquidity_gap"]["value"] == 0
    assert all(v["methodology"] for v in k.values())
    h = kpi.health_score(k)
    assert 0 <= h["score"] <= 100 and h["band"] in ("STRONG", "ADEQUATE", "WEAK")
    assert kpi.trend([(1, 10), (2, 12), (3, 14)])["direction"] == "up"
    bad = dict(f, current_assets=100, cash=10, receivables=20)
    assert any(a["severity"] == "HIGH" for a in kpi.alerts_and_recommendations(kpi.extended(bad)))


# ---- C tax (pure)
def test_zakat_calc_and_reconciliation():
    z = tax.zakat_calc({"equity": 1000, "loans": 200}, {"fixed_assets": 400}, 300, "0.025")
    assert z["base"] == D("800.00") and z["charged_on"] == D("800.00") and z["zakat"] == D("20.00")
    z2 = tax.zakat_calc({"equity": 100}, {"fixed_assets": 400}, 300, "0.025")
    assert z2["basis"] == "ANI floor applied" and z2["zakat"] == D("7.50")
    assert tax.zakat_reconciliation(20, 20)["reconciled"]


def test_invoice_validation():
    inv = dict(number="INV-1", seller_vat="300000000000003", net=100, vat=15, gross=115, kind="AR_INV")
    assert tax.validate_tax_invoice(inv, "0.15") == []
    bad = dict(inv, seller_vat="123", vat=10, gross=115, kind="AR_CN")
    issues = tax.validate_tax_invoice(bad, "0.15", seen_numbers={"INV-1"})
    assert len(issues) >= 4
