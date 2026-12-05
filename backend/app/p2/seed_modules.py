"""Seed Phase 2 module data (fictional). Called from seed_phase2 after the group ledger exists."""
from datetime import date

from . import models as p
from .ifrs import DEFAULT_POLICIES


def seed_ifrs(s):
    for std, k, v, d in DEFAULT_POLICIES:
        s.add(p.IfrsPolicy(standard=std, key=k, value=v, description=d))
    # IFRS 15
    c1 = p.Ifrs15Contract(code="C15-001", customer="Makkah Pilgrim Housing Co. (fictional)", start=date(2026, 1, 1),
                          end=date(2026, 12, 31), transaction_price=9_000_000, variable_consideration=600_000,
                          vc_constraint_pct=0.5, billed_to_date=4_000_000)
    c2 = p.Ifrs15Contract(code="C15-002", customer="Red Sea Logistics Park (fictional)", start=date(2026, 2, 1),
                          end=date(2027, 1, 31), transaction_price=4_800_000, billed_to_date=2_000_000)
    s.add_all([c1, c2]); s.flush()
    s.add_all([
        p.Ifrs15Obligation(contract_id=c1.id, name="Site construction (over time)", standalone_price=7_000_000,
                           method="OVER_TIME", progress_pct=0.55),
        p.Ifrs15Obligation(contract_id=c1.id, name="Equipment supply (point in time)", standalone_price=2_000_000,
                           method="POINT_IN_TIME", delivered=True),
        p.Ifrs15Obligation(contract_id=c2.id, name="Warehouse build (over time)", standalone_price=4_000_000,
                           method="OVER_TIME", progress_pct=0.30),
        p.Ifrs15Obligation(contract_id=c2.id, name="Maintenance 12 months (over time)", standalone_price=800_000,
                           method="OVER_TIME", progress_pct=0.25),
    ])
    # IFRS 16
    s.add_all([
        p.Lease(code="L16-001", description="Head office building, Jeddah", start=date(2026, 1, 1), term_months=60,
                payment=85_000, period_months=1, ibr=0.065),
        p.Lease(code="L16-002", description="Central kitchen Makkah (annual in advance)", start=date(2026, 1, 1),
                term_months=60, payment=420_000, period_months=12, ibr=0.07, in_advance=True),
        p.Lease(code="L16-003", description="Laptops (low value)", start=date(2026, 1, 1), term_months=36, payment=2_500,
                ibr=0.06, low_value=True),
        p.Lease(code="L16-004", description="Event tents (short-term 6 months)", start=date(2026, 3, 1), term_months=6,
                payment=40_000, ibr=0.06, short_term=True),
    ])
    # IFRS 9
    s.add_all([
        p.FinInstrument(code="FI-001", description="Corporate sukuk held to collect (AC)", classification="AC",
                        principal=5_000_000, transaction_cost=60_000, coupon_rate=0.05, term_years=5, start=date(2025, 7, 1),
                        stage=1, pd=0.01, lgd=0.45),
        p.FinInstrument(code="FI-002", description="Loan to joint venture (AC, stage 2)", classification="AC",
                        principal=2_000_000, transaction_cost=0, coupon_rate=0.07, term_years=4, start=date(2025, 3, 1),
                        stage=2, pd=0.06, lgd=0.5),
        p.FinInstrument(code="FI-003", description="Listed equity fund (FVTPL)", classification="FVTPL",
                        principal=1_500_000, fair_value=1_610_000, term_years=3, start=date(2025, 10, 1)),
        p.FinInstrument(code="FI-004", description="Government sukuk (FVOCI)", classification="FVOCI",
                        principal=3_000_000, fair_value=2_940_000, coupon_rate=0.045, term_years=6, start=date(2025, 5, 1),
                        stage=1, pd=0.002, lgd=0.4),
    ])
    for b, r, f in (("CURRENT", 0.006, 0.001), ("1-30", 0.02, 0.003), ("31-60", 0.06, 0.005), ("61-90", 0.15, 0.01),
                    ("90+", 0.42, 0.02)):
        s.add(p.EclMatrix(bucket=b, loss_rate=r, forward_adj=f))
    # IAS 2
    s.add_all([
        p.NrvTest(item_code="FOOD-RICE", description="Basmati rice 25kg bags", qty=8000, cost_unit=95, selling_price_unit=88,
                  cost_to_sell_unit=3),
        p.NrvTest(item_code="CONS-CEM", description="Cement 50kg bags", qty=20000, cost_unit=14, selling_price_unit=19,
                  cost_to_sell_unit=1),
        p.NrvTest(item_code="TRD-GEN", description="Generators 20kVA", qty=12, cost_unit=21_000, selling_price_unit=19_500,
                  cost_to_sell_unit=500),
    ])
    # IAS 36
    s.add_all([
        p.ImpairmentTest(cgu="Catering CGU (Makkah kitchen)", carrying_amount=6_500_000, goodwill=900_000, fvlcd=6_100_000,
                         cash_flows="560000,580000,600000,620000,640000", terminal_growth=0.02, discount_rate=0.105),
        p.ImpairmentTest(cgu="Trading CGU", carrying_amount=3_200_000, goodwill=0, fvlcd=3_000_000,
                         cash_flows="620000,650000,680000,700000,720000", terminal_growth=0.02, discount_rate=0.11),
    ])
    # IAS 37
    s.add_all([
        p.Provision(description="Warranty claims on completed camps", category="PROVISION", probability=0.80,
                    best_estimate=450_000, years_to_settle=1.0, discount_rate=0.05, carried=300_000),
        p.Provision(description="Legal claim by former subcontractor", category="PROVISION", probability=0.65,
                    best_estimate=1_200_000, years_to_settle=2.0, discount_rate=0.06, carried=0),
        p.Provision(description="Customs dispute (possible)", category="CONTINGENT_LIABILITY", probability=0.25,
                    best_estimate=700_000),
        p.Provision(description="Insurance recovery claim", category="CONTINGENT_ASSET", probability=0.60, best_estimate=350_000),
    ])
    # IAS 12 (taxable share = non-Saudi shareholders' share, fictional 20%)
    s.add_all([
        p.TempDiff(description="Accelerated tax depreciation", kind="ASSET", carrying=8_000_000, tax_base=6_500_000,
                   taxable_share=0.20),
        p.TempDiff(description="End-of-service benefit provision", kind="LIABILITY", carrying=2_400_000, tax_base=0,
                   taxable_share=0.20),
        p.TempDiff(description="ECL allowance on receivables", kind="ASSET", carrying=-300_000, tax_base=0, taxable_share=0.20),
    ])


def seed_modules(s):
    seed_ifrs(s)
    s.flush()
