"""Seed the fictional group: entities, branches, FX rates, subsidiary ledgers, intercompany flows."""
from datetime import date

from sqlalchemy import select

from . import models as p
from .fx import gpost, set_rate, fx_invoice, fx_settle, revalue

ENTITIES = [
    ("ALFA", "ALFA Integrated Services Company", "شركة ألفا للخدمات المتكاملة", "SA", "SAR", 100, True, 1.0),
    ("CAT", "ALFA Catering Company", "شركة ألفا للإعاشة", "SA", "SAR", 100, False, 1.0),
    ("HJS", "ALFA Hajj Services LLC", "ألفا لخدمات الحج", "SA", "SAR", 80, False, 1.0),
    ("EGY", "ALFA Egypt Contracting S.A.E.", "ألفا مصر للمقاولات", "EG", "EGP", 100, False, 0.0762),
    ("GTR", "ALFA Gulf Trading FZE", "ألفا الخليج للتجارة", "AE", "USD", 100, False, 3.75),
]
BRANCHES = [
    ("ALFA-JED", "ALFA", "Jeddah Head Office", "المكتب الرئيسي - جدة", "Jeddah"),
    ("ALFA-RUH", "ALFA", "Riyadh Branch", "فرع الرياض", "Riyadh"),
    ("CAT-MAK", "CAT", "Makkah Central Kitchen", "المطبخ المركزي - مكة", "Makkah"),
    ("HJS-MED", "HJS", "Madinah Hajj Office", "مكتب الحج - المدينة", "Madinah"),
    ("EGY-CAI", "EGY", "Cairo Head Office", "المكتب الرئيسي - القاهرة", "Cairo"),
    ("GTR-DXB", "GTR", "Dubai Trading Office", "مكتب دبي", "Dubai"),
]
# (date, ccy, spot, average) fictional configurable rates, SAR per 1 unit
RATES = {
    "EUR": [(date(2025, 1, 1), 4.00), (date(2025, 6, 30), 4.20), (date(2025, 11, 15), 4.30), (date(2025, 12, 31), 4.42),
            (date(2026, 1, 20), 4.48), (date(2026, 3, 31), 4.30), (date(2026, 6, 30), 4.35)],
    "GBP": [(date(2025, 1, 1), 4.70), (date(2025, 12, 31), 5.05), (date(2026, 3, 31), 5.00)],
    "EGP": [(date(2025, 1, 1), 0.0762), (date(2025, 7, 1), 0.0775), (date(2025, 12, 31), 0.0790)],
    "USD": [(date(2025, 1, 1), 3.75)],
}
AVG = {"EUR": 4.15, "GBP": 4.88, "EGP": 0.0770, "USD": 3.75}


def seed_fx(s):
    for ccy, pts in RATES.items():
        for d, r in pts:
            set_rate(s, d, ccy, r, "SPOT", "configured (fictional sample rate)")
    for ccy, r in AVG.items():
        set_rate(s, date(2025, 12, 31), ccy, r, "AVERAGE", "configured (fictional FY2025 average)")


def seed_group(s):
    for code, en, ar, ctry, ccy, pct, parent, hist in ENTITIES:
        s.add(p.Entity(code=code, name_en=en, name_ar=ar, country=ctry, functional_ccy=ccy, ownership_pct=pct,
                       is_parent=parent, hist_rate=hist))
    s.flush()
    ids = {e.code: e.id for e in s.execute(select(p.Entity)).scalars()}
    for code, ent, en, ar, city in BRANCHES:
        s.add(p.Branch(code=code, entity_id=ids[ent], name_en=en, name_ar=ar, city=city))
    s.flush()
    seed_fx(s)
    Y = 2025
    # --- capital and investments
    caps = {"CAT": (5_000_000, "SAR"), "HJS": (3_000_000, "SAR"), "EGY": (50_000_000, "EGP"), "GTR": (1_000_000, "USD")}
    for code, (cap, ccy) in caps.items():
        ent = s.get(p.Entity, ids[code])
        gpost(s, code, date(Y, 1, 2), "Share capital injection",
              [{"account": "1102", "debit": cap}, {"account": "3101", "credit": cap}], currency=ccy,
              source="CAPITAL")
        inv_sar = cap * ent.hist_rate * ent.ownership_pct / 100
        gpost(s, "ALFA", date(Y, 1, 2), f"Investment in {code}",
              [{"account": "1710", "debit": round(inv_sar, 2)}, {"account": "1102", "credit": round(inv_sar, 2)}],
              source="INVEST")
    # EGY and GTR capital rate: functional=EGP/USD -> rate 1.0 in functional ccy (capital recorded in EGP / USD)
    # --- operating activity per subsidiary (monthly, functional currency)
    def month(code, m, rev, cogs, opex, collect=0.9, rev_acct="4102", br=None):
        d = date(Y, m, 15)
        vat = rev * 0.15
        gpost(s, code, d, f"Sales {Y}-{m:02d}", [{"account": "1201", "debit": rev + vat}, {"account": rev_acct, "credit": rev},
              {"account": "2201", "credit": vat}], source="SALES", branch=br)
        gpost(s, code, d, f"Cost of sales {Y}-{m:02d}", [{"account": "5101", "debit": cogs},
              {"account": "2101", "credit": cogs}], source="COGS", branch=br)
        gpost(s, code, d, f"Operating expenses {Y}-{m:02d}", [{"account": "6101", "debit": opex},
              {"account": "1102", "credit": opex}], source="OPEX", branch=br)
        gpost(s, code, d, f"Collections {Y}-{m:02d}", [{"account": "1102", "debit": round((rev + vat) * collect, 2)},
              {"account": "1201", "credit": round((rev + vat) * collect, 2)}], source="RECEIPT", branch=br)
        gpost(s, code, d, f"Supplier payments {Y}-{m:02d}", [{"account": "2101", "debit": round(cogs * 0.85, 2)},
              {"account": "1102", "credit": round(cogs * 0.85, 2)}], source="PAYMENT", branch=br)
    for m in range(1, 13):
        month("CAT", m, 1_000_000 + 20_000 * m, 640_000 + 12_000 * m, 110_000, br="CAT-MAK")
    hajj = {4: 600_000, 5: 1_500_000, 6: 2_500_000, 7: 1_000_000}
    for m, rev in hajj.items():
        month("HJS", m, rev, rev * 0.72, 90_000, 0.85, "4102", "HJS-MED")
    for m in range(1, 13):
        month("EGY", m, 10_000_000 + 150_000 * m, 8_300_000 + 90_000 * m, 900_000, 0.88, "4101", "EGY-CAI")
        month("GTR", m, 330_000 + 5_000 * m, 262_000 + 3_000 * m, 28_000, 0.92, "4103", "GTR-DXB")
    # fixed assets and depreciation
    for code, amt in (("CAT", 1_200_000), ("EGY", 14_000_000), ("GTR", 120_000)):
        gpost(s, code, date(Y, 1, 20), "Purchase of equipment", [{"account": "1504", "debit": amt},
              {"account": "1102", "credit": amt}], source="CAPEX")
        gpost(s, code, date(Y, 12, 31), "Annual depreciation", [{"account": "6901", "debit": amt * 0.12},
              {"account": "1554", "credit": amt * 0.12}], source="DEPR")
    # --- intercompany
    # IC-001 services: CAT -> ALFA catering of staff camps, SAR 600k, ALFA pays 200k (matched both sides)
    gpost(s, "CAT", date(Y, 3, 31), "IC catering services to ALFA", [{"account": "1290", "debit": 600_000},
          {"account": "4990", "credit": 600_000}], source="IC_SERVICE", ic_ref="IC-001", ic_partner="ALFA")
    gpost(s, "ALFA", date(Y, 3, 31), "IC catering services from CAT", [{"account": "6990", "debit": 600_000},
          {"account": "2190", "credit": 600_000}], source="IC_SERVICE", ic_ref="IC-001", ic_partner="CAT")
    gpost(s, "ALFA", date(Y, 6, 30), "IC settlement to CAT", [{"account": "2190", "debit": 200_000},
          {"account": "1102", "credit": 200_000}], source="IC_SETTLE", ic_ref="IC-001", ic_partner="CAT")
    gpost(s, "CAT", date(Y, 6, 30), "IC settlement from ALFA", [{"account": "1102", "debit": 200_000},
          {"account": "1290", "credit": 200_000}], source="IC_SETTLE", ic_ref="IC-001", ic_partner="ALFA")
    # IC-002 management fee ALFA -> HJS: ALFA books 300,000; HJS books 295,000 (disputed 5,000: reconciliation item)
    gpost(s, "ALFA", date(Y, 9, 30), "IC management fee to HJS", [{"account": "1290", "debit": 300_000},
          {"account": "4990", "credit": 300_000}], source="IC_SERVICE", ic_ref="IC-002", ic_partner="HJS")
    gpost(s, "HJS", date(Y, 9, 30), "IC management fee from ALFA", [{"account": "6990", "debit": 295_000},
          {"account": "2190", "credit": 295_000}], source="IC_SERVICE", ic_ref="IC-002", ic_partner="ALFA")
    # IC-003 loan ALFA -> EGY, USD 1,000,000 (EGY functional EGP: monetary item revalued at year end)
    gpost(s, "ALFA", date(Y, 7, 1), "IC loan to EGY (USD 1,000,000)", [{"account": "1290", "debit": 1_000_000},
          {"account": "1102", "credit": 1_000_000}], currency="USD", source="IC_LOAN", ic_ref="IC-003", ic_partner="EGY")
    egy = s.get(p.Entity, ids["EGY"])
    gpost(s, "EGY", date(Y, 7, 1), "IC loan from ALFA (USD 1,000,000)", [{"account": "1102", "debit": 1_000_000},
          {"account": "2190", "credit": 1_000_000}], currency="USD", source="IC_LOAN", ic_ref="IC-003", ic_partner="ALFA")
    s.add(p.FxOpenItem(entity_id=ids["EGY"], kind="LOAN", ref="IC-003", ccy="USD", fc_amount=1_000_000,
                       carrying_rate=3.75 / 0.0775, date=date(Y, 7, 1), control_account="2190"))
    # IC-004 goods: GTR sells trading goods to ALFA, USD 400,000 (SAR 1.5m); 40% resold, 60% in inventory
    gpost(s, "GTR", date(Y, 10, 10), "IC sale of goods to ALFA", [{"account": "1290", "debit": 400_000},
          {"account": "4990", "credit": 400_000}], source="IC_GOODS", ic_ref="IC-004", ic_partner="ALFA")
    gpost(s, "ALFA", date(Y, 10, 10), "IC purchase of goods from GTR", [{"account": "1304", "debit": 400_000},
          {"account": "2190", "credit": 400_000}], currency="USD", source="IC_GOODS", ic_ref="IC-004", ic_partner="GTR")
    gpost(s, "ALFA", date(Y, 12, 15), "Goods from GTR sold onward (40%)", [{"account": "5101", "debit": 600_000},
          {"account": "1304", "credit": 600_000}], source="IC_GOODS_COGS")
    s.add(p.ModelAssumption(model="consolidation", key="ic_inventory_unrealised_profit", value=225_000.0,
                            label_en="Unrealised IC profit in closing inventory (SAR)",
                            label_ar="ربح غير محقق في المخزون (ريال)"))
    # GTR foreign-currency trade: EUR sale, revalued at year end (unrealised), settled in 2026 (realized)
    fx_invoice(s, "GTR", "AR", "EUR", 250_000, date(Y, 11, 15), "4103", "GTR-EUR-001")
    revalue(s, "GTR", date(Y, 12, 31))
    revalue(s, "EGY", date(Y, 12, 31))
    fx_settle(s, "GTR", "GTR-EUR-001", 250_000, date(2026, 1, 20))
    # entity access
    for u, e, lvl in (("accountant", "CAT", "POST"), ("accountant", "HJS", "READ"),
                      ("cost.controller", "EGY", "READ")):
        s.add(p.UserEntityAccess(username=u, entity_code=e, level=lvl))
    s.flush()
