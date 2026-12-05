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


def seed_contracting(s):
    from sqlalchemy import select
    from .. import models as m
    codes = [r.code for r in s.execute(select(m.Project).order_by(m.Project.code)).scalars()]
    projs = {r.code: r for r in s.execute(select(m.Project)).scalars()}
    use = codes[:3]
    for c in use:
        pr = projs[c]
        cv = float(pr.contract_value or 0) or 5_000_000.0
        bc = float(pr.budget_cost or 0) or cv * 0.85
        items = [("1.01", "Earthworks and site preparation", "m3", 12000, 0.08, 1.0), ("1.02", "Concrete works", "m3", 3200, 0.22, 0.85),
                 ("1.03", "Steel structure", "ton", 480, 0.30, 0.6), ("1.04", "Finishes and MEP", "lot", 1, 0.25, 0.4),
                 ("1.05", "External works", "m2", 8000, 0.15, 0.2)]
        base = bc / sum(q * f for _, _, _, q, f, _ in items)
        for no, desc, unit, qty, f, done in items:
            unit_cost = round(base * f, 2)
            s.add(p.BoqItem(project_code=c, item_no=no, description=desc, unit=unit, qty=qty, unit_cost=unit_cost,
                            markup_pct=round((cv / bc - 1) * 100, 2), executed_qty=qty * done,
                            actual_cost_to_date=round(unit_cost * qty * done * 1.03, 2)))
        cum = 0.0
        for n in range(1, 5):
            cum += cv * 0.12
            s.add(p.Ipc(project_code=c, no=n, date=date(2025, 3 * n, 28), cumulative_work_done=round(cum, 2)))
        s.add(p.VariationOrder(project_code=c, no="VO-01", description="Additional access road", value=round(cv * 0.03, 2),
                               cost=round(cv * 0.022, 2), status="APPROVED"))
        s.add(p.VariationOrder(project_code=c, no="VO-02", description="Design change, MEP", value=round(cv * 0.02, 2),
                               cost=round(cv * 0.016, 2), status="PENDING"))
        s.add(p.Claim(project_code=c, no="CL-01", description="Extension of time costs", amount=round(cv * 0.04, 2), probability=0.8))
        s.add(p.Claim(project_code=c, no="CL-02", description="Idle equipment", amount=round(cv * 0.02, 2), probability=0.4))
        s.add(p.ProjectCostForecast(project_code=c, cost_to_date=0, cost_to_complete=round(bc * 0.45, 2), months_remaining=6,
                                    payment_delay_days=60))
    for k, v in {"site_overhead_pct": 0.06, "head_office_pct": 0.04, "contingency_pct": 0.03, "bond_insurance_pct": 0.012,
                 "profit_pct": 0.08, "vat_pct": 0.15}.items():
        s.add(p.ModelAssumption(model="tender", key=k, value=v, label_en=k, label_ar=k))


def seed_catering(s):
    seasons = [("HAJJ-2025", "HAJJ", [("HJ-MAK", "Hajj Makkah camps (fictional)", "مخيمات الحج - مكة", 145_000, 7_000, 900, 18, 0, 3_350),
                                      ("HJ-MIN", "Hajj Mina and Arafat (fictional)", "الحج - منى وعرفات", 52_000, 3_000, 400, 6, 0, 2_900)]),
               ("RAMADAN-2025", "CATERING", [("RM-IFT", "Iftar program, labor camps (fictional)", "برنامج إفطار", 90_000, 2_200, 0, 30, 14.5, 0)]),
               ("STD-2025", "CATERING", [("STD-IND", "Industrial camp catering (fictional)", "إعاشة معسكرات صناعية", 180_000, 5_400, 0, 365, 17.0, 0)])]
    for season, kind, cs in seasons:
        for code, en, ar, meals, waste, pilg, days, ppm, ppp in cs:
            s.add(p.CateringContract(code=code, name_en=en, name_ar=ar, season=season, kind=kind, meals_served=meals,
                                     meals_wasted=waste, pilgrims=pilg, days=days, price_per_meal=ppm, price_per_pilgrim=ppp))
            rev = meals * ppm if ppm else pilg * ppp
            price_basis = rev
            shares = {"FOOD": 0.38, "LABOR": 0.20, "OVERHEAD": 0.07, "PROCUREMENT": 0.05, "TRANSPORT": 0.06}
            if kind == "HAJJ":
                shares = {"FOOD": 0.34, "LABOR": 0.22, "OVERHEAD": 0.09, "PROCUREMENT": 0.06, "TRANSPORT": 0.10}
            for cat, sh in shares.items():
                s.add(p.CateringLine(contract=code, season=season, category=cat, amount=round(price_basis * sh * (1.0 + (0.03 if code == "RM-IFT" and cat == "FOOD" else 0)), 2)))


def seed_treasury(s):
    from ..ledger import balance
    a = {c: -balance(s, c, upto=date(2025, 12, 31)) for c in ("2401", "2402", "2403")}
    s.add_all([
        p.BankFacility(bank="Al-Rajhi Bank", kind="TERM_LOAN", limit=1_500_000, drawn=a["2401"], rate_pct=6.5, maturity=date(2028, 6, 30), amortizing=True),
        p.BankFacility(bank="Saudi National Bank", kind="TERM_LOAN", limit=1_000_000, drawn=a["2402"], rate_pct=6.8, maturity=date(2027, 12, 31), amortizing=True),
        p.BankFacility(bank="Riyad Bank", kind="REVOLVER", limit=800_000, drawn=a["2403"], rate_pct=7.1, maturity=date(2026, 9, 30)),
        p.BankFacility(bank="Al-Rajhi Bank", kind="LG", limit=2_000_000, drawn=950_000, rate_pct=1.5, maturity=date(2026, 12, 31)),
        p.BankFacility(bank="Saudi National Bank", kind="OVERDRAFT", limit=300_000, drawn=0, rate_pct=8.0, maturity=date(2026, 6, 30)),
    ])
    s.add_all([
        p.Covenant(bank="Al-Rajhi Bank", metric="NET_DEBT_EBITDA", op="<=", threshold=3.0),
        p.Covenant(bank="Al-Rajhi Bank", metric="CURRENT_RATIO", op=">=", threshold=1.2),
        p.Covenant(bank="Saudi National Bank", metric="DSCR", op=">=", threshold=1.25),
        p.Covenant(bank="Saudi National Bank", metric="GEARING", op="<=", threshold=0.50),
        p.Covenant(bank="Riyad Bank", metric="INTEREST_COVER", op=">=", threshold=3.0),
    ])


_old_seed_modules = seed_modules


def seed_modules(s):  # noqa: F811
    from . import modeling, corpfin
    s.flush()
    _old_seed_modules(s)
    modeling.seed_assumption_rows(s)
    corpfin.seed_cf_rows(s)
    s.flush()
    seed_contracting(s)
    seed_catering(s)
    seed_treasury(s)
    from .compliance_seed import seed_compliance
    seed_compliance(s)
    s.flush()
