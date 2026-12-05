"""IFRS test cases with expected results worked out by hand (independent of the code under test).
These test calculation mechanics on small examples. They do not establish full IFRS compliance."""
from decimal import Decimal as D

from app.p2 import ifrs
from app.p2 import models as p2m
from app.p3 import ifrs3


def test_ifrs16_three_annual_payments_in_arrears():
    # PV = 100,000 x (1/1.10 + 1/1.21 + 1/1.331) = 100,000 x 2.4868520 = 248,685.20
    lease = p2m.Lease(code="T", description="t", term_months=36, payment=D("100000"), period_months=12, ibr=0.10, in_advance=False)
    s = ifrs.lease_schedule(lease)
    assert s["liability0"] == D("248685.20")
    assert s["rows"][0]["interest"] == D("24868.52")            # 10% of 248,685.20
    assert abs(s["rows"][-1]["closing"]) <= D("0.05")           # liability fully paid off
    assert s["total_payments"] == D("300000")


def test_ifrs9_effective_interest_rate_single_flow():
    # 1,000 today, 1,100 in one year -> 10%
    assert abs(ifrs.eir(1000, [(1, 1100)]) - 0.10) < 1e-9


def test_ifrs9_ecl_matrix():
    out = ifrs3.ecl_matrix({"current": 1000000, "1-30": 200000}, {"current": 0.01, "1-30": 0.05})
    assert out["total"] == D("20000.00")                        # 10,000 + 10,000
    out2 = ifrs3.ecl_matrix({"current": 1000000}, {"current": 0.01}, forward_adj=0.005)
    assert out2["total"] == D("15000.00")                       # 1.5% x 1,000,000


def test_ias16_revaluation_increase_reverses_prior_loss_first():
    r = ifrs3.revalue(800, 1000, prior_pl_loss=50)
    assert (r["reversal_to_pl"], r["surplus_to_oci"], r["loss_to_pl"]) == (D("50.00"), D("150.00"), D("0"))


def test_ias16_revaluation_decrease_uses_surplus_then_pl():
    r = ifrs3.revalue(1000, 700, existing_surplus=100)
    assert r["surplus_to_oci"] == D("-100.00") and r["loss_to_pl"] == D("200.00")


def test_ias2_nrv():
    # cost 1,000 vs NRV 1,500 - 100 = 1,400 -> no write-down ; cost 1,000 vs NRV 900 - 50 = 850 -> write-down 150
    assert ifrs3.nrv_writedown(1000, 1500, 100)["required_writedown"] == D("0.00")
    r = ifrs3.nrv_writedown(1000, 900, 50)
    assert r["nrv"] == D("850.00") and r["required_writedown"] == D("150.00")


def test_ias21_translation_difference():
    # 1,000 FC: 3,750 SAR at transaction rate 3.75, 3,800 at closing 3.80 -> exchange difference 50
    r = ifrs3.translate_monetary(1000, 3.75, 3.80)
    assert (r["carrying"], r["closing"], r["fx_difference"]) == (D("3750.00"), D("3800.00"), D("50.00"))


def test_ias10_adjusting_vs_non_adjusting():
    from datetime import date
    a = ifrs3.classify_event_after_period(date(2026, 1, 20), date(2025, 12, 31), date(2026, 3, 1), True)
    b = ifrs3.classify_event_after_period(date(2026, 1, 20), date(2025, 12, 31), date(2026, 3, 1), False)
    c = ifrs3.classify_event_after_period(date(2026, 4, 20), date(2025, 12, 31), date(2026, 3, 1), True)
    assert "adjust" in str(a).lower() and "non" in str(b).lower() and a != b and c != a


def test_ias7_reconciles_when_cash_movement_matches():
    r = ifrs3.cash_flow_indirect(1000, 200, 50, 100, 50, 80, 100, 300, 0, 500, 200, 100, 0, 1000, 1330)
    # CFO = 1000+200+50-100-50+80-100-0 = 1080 ; CFI = -300 ; CFF = 500-200-100 = 200 ; net = 980
    assert r["operating"] == D("1080.00") and r["investing"] == D("-300.00") and r["financing"] == D("200.00")
    assert r["net_change"] == D("980.00") and r["unexplained"] == D("-650.00") and r["reconciles"] is False
    ok = ifrs3.cash_flow_indirect(1000, 200, 50, 100, 50, 80, 100, 300, 0, 500, 200, 100, 0, 1000, 1980)
    assert ok["reconciles"] is True
