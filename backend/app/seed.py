"""Seed the FY2025 demonstration dataset. Every figure is produced by posting real transactions
through the accounting engine; nothing is inserted as a report total.

Run:  python -m app.seed [--reset]
"""
import json
import random
import sys
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select, type_coerce

from . import models as m
from .db import Money
m.Money = Money
from .accounting import audit, close_fiscal_year, create_entry, lock_period, q2
from .coa import ALL_ACCOUNTS, COST_CENTERS, normal_side
from .db import Base, SessionLocal, engine
from .security import hash_password
from .seed_data import *
from . import services as svc
from .p2 import models as _p2_models  # noqa: F401  (registers Phase 2 tables)
from .p3 import models as _p3_models  # noqa: F401  (registers Phase 3 tables)
from .p4 import models as _p4_models  # noqa: F401  (registers v2.2.0 tables so --reset can drop them in order)

D = Decimal
YEAR = 2025
import os as _os, secrets as _secrets
# Demo-only default. In production set ALFA_DEMO_PASSWORD, or ALFA_ENV=production generates a random one
# (printed once at seed time).
if _os.getenv("ALFA_DEMO_PASSWORD"):
    DEMO_PASSWORD = _os.environ["ALFA_DEMO_PASSWORD"]
elif _os.getenv("ALFA_ENV") == "production":
    DEMO_PASSWORD = _secrets.token_urlsafe(14) + "aA1!"
    print("Generated seed password (shown once):", DEMO_PASSWORD)
else:
    DEMO_PASSWORD = "Demo@2025!"
USERS = [
    ("admin", "System Administrator", "مدير النظام", "SYSTEM_ADMIN"),
    ("finance.manager", "Finance Manager", "المدير المالي", "FINANCE_MANAGER"),
    ("chief.accountant", "Chief Accountant", "كبير المحاسبين", "CHIEF_ACCOUNTANT"),
    ("accountant", "Accountant", "محاسب", "ACCOUNTANT"),
    ("cost.controller", "Cost Controller", "مراقب التكاليف", "COST_CONTROLLER"),
    ("auditor", "Internal Auditor", "المراجع الداخلي", "INTERNAL_AUDITOR"),
    ("executive", "Executive Management", "الإدارة التنفيذية", "EXECUTIVE"),
    ("treasury.officer", "Treasury Officer", "مسؤول الخزينة", "TREASURY_OFFICER"),
    ("tax.specialist", "Tax Specialist", "أخصائي ضرائب", "TAX_SPECIALIST"),
    ("financial.analyst", "Financial Analyst", "محلل مالي", "FINANCIAL_ANALYST"),
]


def spread(total, weights, step=1):
    """Split an integer total across weights in multiples of `step`, summing exactly to total."""
    total = int(total)
    sw = float(sum(weights)) or 1.0
    raw = [total * w / sw for w in weights]
    units = [int(round(r / step)) for r in raw]
    diff = total // step - sum(units)
    # fix remainder on largest buckets
    order = sorted(range(len(weights)), key=lambda i: -weights[i])
    i = 0
    while diff != 0 and order:
        units[order[i % len(order)]] += 1 if diff > 0 else -1
        diff += -1 if diff > 0 else 1
        i += 1
    out = [u * step for u in units]
    out[order[0]] += total - sum(out)  # remainder smaller than step
    return out


def norm(ws):
    s = sum(ws)
    return [w / s for w in ws]


def eom(y, mth):
    return date(y, mth, monthrange(y, mth)[1])


def seed(reset=False, verbose=True):
    rng = random.Random(2025)
    if reset:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    s = SessionLocal()
    if s.execute(select(func.count(m.Account.id))).scalar():
        print("Database already seeded. Use --reset to rebuild.")
        return
    cache, cc_cache = {}, {}

    # ---------------------------------------------------------------- master data
    for u, en, ar, role in USERS:
        s.add(m.User(username=u, full_name=en, full_name_ar=ar, role=role, password_hash=hash_password(DEMO_PASSWORD)))
    for code, en, ar, typ, sub in ALL_ACCOUNTS:
        s.add(m.Account(code=code, name_en=en, name_ar=ar, type=typ, subtype=sub, normal_side=normal_side(typ, sub),
                        is_control="AR" if code == "1201" else ("AP" if code == "2101" else None)))
    for c, en, ar in COST_CENTERS:
        s.add(m.CostCenter(code=c, name_en=en, name_ar=ar))
    for mth in range(1, 13):
        s.add(m.Period(year=YEAR, month=mth, locked=False))
    s.flush()
    cust = {}
    for code, en, ar, city, lim, terms in CUSTOMERS:
        c = m.Customer(code=code, name_en=en, name_ar=ar, city=city, credit_limit=lim, terms_days=terms,
                       vat_no="3000" + code[1:] + "000003")
        s.add(c); cust[code] = c
    sup = {}
    for code, en, ar, city, terms, cat in SUPPLIERS:
        x = m.Supplier(code=code, name_en=en, name_ar=ar, city=city, terms_days=terms, category=cat,
                       vat_no="3100" + code[1:] + "000003")
        s.add(x); sup[code] = x
    s.flush()
    proj = {}
    for (code, en, ar, ccode, act, racc, cc, cv, bc, pcost, pinv, ctc, ret, units, uname, sd, ed) in PROJECTS:
        p = m.Project(code=code, name_en=en, name_ar=ar, customer_id=cust[ccode].id, activity=act, revenue_account=racc,
                      cost_center_code=cc, contract_value=cv, budget_cost=bc, prior_cost=pcost, prior_invoiced=pinv,
                      cost_to_complete=ctc, retention_pct=ret, units=units, unit_name=uname, start_date=sd, end_date=ed)
        s.add(p); proj[code] = p
    bank_p = m.BankAccount(code="BA-01", name="Petty Cash - Head Office", bank="Cash", gl_code="1101", kind="CASH")
    bank_r = m.BankAccount(code="BA-02", name="Al-Rajhi Operating Account", bank="Al-Rajhi Bank (demo)", gl_code="1102",
                           iban="SA0380000000608010167519", kind="BANK")
    bank_s = m.BankAccount(code="BA-03", name="SNB Collections Account", bank="Saudi National Bank (demo)", gl_code="1103",
                           iban="SA4420000001234567891234", kind="BANK")
    s.add_all([bank_p, bank_r, bank_s])
    s.flush()
    for code, en, ar, ca, aa, life in ASSET_CATEGORIES:
        s.add(m.AssetCategory(code=code, name_en=en, name_ar=ar, cost_account=ca, accum_account=aa, default_life_months=life))
    s.flush()
    cats = {c.code: c for c in s.execute(select(m.AssetCategory)).scalars()}
    ccs = {c.code: c for c in s.execute(select(m.CostCenter)).scalars()}

    # ---------------------------------------------------------------- fixed asset register (depreciation tuned to SAR 300,000)
    assets = []
    life_factor = _solve_life_factor()
    for (code, name, cat, cost, accum, life, salv, cc, acq) in OPENING_ASSETS:
        lm = max(12, int(round(life * 12 * life_factor)))
        a = m.FixedAsset(code=code, name=name, category_id=cats[cat].id, cost_center_id=ccs[cc].id, acquisition_date=acq,
                         cost=cost, salvage=q2(cost * salv), life_months=lm, opening_accum=accum)
        assets.append(a)
    for (code, name, cat, cost, life, salv, cc, acq) in ASSET_ADDITIONS:
        a = m.FixedAsset(code=code, name=name, category_id=cats[cat].id, cost_center_id=ccs[cc].id, acquisition_date=acq,
                         cost=cost, salvage=q2(cost * salv), life_months=life * 12, opening_accum=0)
        assets.append(a)
    _plug_depreciation(assets, YEAR, D("300000"))
    s.add_all(assets)
    s.flush()
    asset_by_code = {a.code: a for a in assets}

    # ---------------------------------------------------------------- inventory master
    items = {}
    for sku, en, ar, unit, gl, ov, cv, price, issues in INVENTORY:
        it = m.InventoryItem(sku=sku, name_en=en, name_ar=ar, unit=unit, gl_code=gl)
        s.add(it); items[sku] = it
    s.flush()

    # ---------------------------------------------------------------- opening balance journal (1 Jan 2025)
    OD = date(YEAR, 1, 1)
    L = []
    def dr(acc, amt, **kw): L.append({"account": acc, "debit": amt, **kw})
    def cr(acc, amt, **kw): L.append({"account": acc, "credit": amt, **kw})
    dr("1101", 10000, bank_account_id=bank_p.id); dr("1102", 400000, bank_account_id=bank_r.id)
    dr("1103", 90000, bank_account_id=bank_s.id)
    ar_open_docs = []
    for ccode, d, gross in OPENING_AR:
        dr("1201", gross, customer_id=cust[ccode].id, description=f"Opening invoice {ccode} {d}")
    for sku, en, ar, unit, gl, ov, cv, price, issues in INVENTORY:
        dr(gl, ov, description=f"Opening stock {sku}")
    dr("1401", 80000); dr("1402", 50000); dr("1403", 20000)
    for a in assets:
        if a.opening_accum or a.acquisition_date < OD:
            dr(a.category.cost_account, a.cost, description=f"Opening cost {a.code}")
            cr(a.category.accum_account, a.opening_accum, description=f"Opening accumulated depreciation {a.code}")
    for scode, d, gross in OPENING_AP:
        cr("2101", gross, supplier_id=sup[scode].id, description=f"Opening bill {scode} {d}")
    cr("2103", 100000); cr("2112", 30000); cr("2113", 30000); cr("2111", 15000); cr("2115", 80000)
    cr("2301", 45000); cr("2201", 150000)
    cr("2401", 900000); cr("2402", 520000)
    cr("3101", 1500000); cr("3102", 500000)
    open_entry = create_entry(s, date=OD, description="Opening balances 1 January 2025", lines=L, user="system",
                              entry_type="OPENING", source="OPENING", post=True, _cache=cache, _cc_cache=cc_cache)
    # opening subledger documents
    ar_docs, ap_docs = {}, {}
    for i, (ccode, d, gross) in enumerate(OPENING_AR, 1):
        net = q2(D(gross) / D("1.15")); vat = q2(D(gross) - net)
        doc = m.Document(number=f"INV-2024-{i:05d}", kind="AR_INV", date=d, due_date=d + timedelta(days=cust[ccode].terms_days),
                         customer_id=cust[ccode].id, category="4101", net=net, vat=vat, gross=q2(gross),
                         description="Opening balance invoice", is_opening=True, entry_id=open_entry.id)
        s.add(doc); ar_docs[doc.number] = doc
    for i, (scode, d, gross) in enumerate(OPENING_AP, 1):
        net = q2(D(gross) / D("1.15")); vat = q2(D(gross) - net)
        doc = m.Document(number=f"BILL-2024-{i:05d}", kind="AP_INV", date=d, due_date=d + timedelta(days=sup[scode].terms_days),
                         supplier_id=sup[scode].id, category="5105", net=net, vat=vat, gross=q2(gross),
                         description="Opening balance bill", is_opening=True, entry_id=open_entry.id)
        s.add(doc); ap_docs[doc.number] = doc
    for a in assets:
        pass
    for sku, en, ar, unit, gl, ov, cv, price, issues in INVENTORY:
        s.add(m.InventoryMovement(item_id=items[sku].id, date=OD, kind="OPENING", qty=round(ov / price, 3), value=ov,
                                  entry_id=open_entry.id, reference="OPENING"))
    s.flush()

    # ================================================================ plan FY2025 events
    events = []  # (date, order, kind, payload)
    def ev(d, order, kind, **payload): events.append((d, order, kind, payload))

    months = list(range(1, 13))
    revw = {p: norm(w) for p, w in REV_WEIGHTS.items()}
    # --- AR invoices
    ar_plan = []  # dicts with key
    for pcode, total in PROJECT_REVENUE.items():
        p = proj[pcode]
        amts = spread(total, revw[pcode], step=1000)
        for mi, amt in zip(months, amts):
            if amt <= 0:
                continue
            parts = [amt] if amt < 800000 else [amt // 2 // 1000 * 1000, amt - amt // 2 // 1000 * 1000]
            for k, part in enumerate(parts):
                day = 28 if len(parts) == 1 or k == 1 else 14
                d = date(YEAR, mi, min(day, monthrange(YEAR, mi)[1]) - (rng.randint(0, 2) if day == 28 else 0))
                key = f"AR-{pcode}-{mi}-{k}"
                rec = dict(key=key, project=pcode, customer=p.customer.code if False else None, date=d, net=part,
                           account=p.revenue_account, cc=p.cost_center_code)
                ar_plan.append(rec)
    cust_of_proj = {code: ccode for (code, *_r) in [(x[0], x[3]) for x in PROJECTS] for ccode in [dict((x[0], x[3]) for x in PROJECTS)[code]]}
    for r in ar_plan:
        r["customer"] = cust_of_proj[r["project"]]
        r["gross"] = D(r["net"]) * D("1.15")
        r["due"] = r["date"] + timedelta(days=cust[r["customer"]].terms_days)
        ev(r["date"], 10, "AR_INV", rec=r)
    # credit notes (against the invoice of the month before)
    cn_plan = []
    for pcode, (net, mth, day) in CREDIT_NOTES.items():
        target = max([r for r in ar_plan if r["project"] == pcode and r["date"].month == mth - 1], key=lambda r: r["date"])
        cn = dict(key=f"CN-{pcode}", invoice=target["key"], net=net, date=date(YEAR, mth, day), customer=target["customer"],
                  gross=D(net) * D("1.15"))
        cn_plan.append(cn)
        ev(cn["date"], 11, "AR_CN", rec=cn)

    # --- AR collections plan (FIFO per customer to reach target closing balances)
    receipts = defaultdict(list)  # (cust, date) -> [(doc_ref, amount)]
    for ccode in cust:
        docs = []
        for name, d in ar_docs.items():
            if d.customer_id == cust[ccode].id:
                docs.append(dict(ref=("open", name), date=d.date, due=d.due_date, open=d.gross))
        for r in ar_plan:
            if r["customer"] == ccode:
                docs.append(dict(ref=("plan", r["key"]), date=r["date"], due=r["due"], open=q2(r["gross"])))
        for cn in cn_plan:
            if cn["customer"] == ccode:
                for dd in docs:
                    if dd["ref"] == ("plan", cn["invoice"]):
                        dd["open"] = q2(dd["open"] - q2(cn["gross"]))
        docs.sort(key=lambda x: x["date"])
        collect = sum(d["open"] for d in docs) - D(AR_TARGET[ccode])
        assert collect >= 0, (ccode, collect)
        lag = AR_LAG[ccode]
        for dd in docs:
            if collect <= 0:
                break
            take = min(dd["open"], collect)
            collect -= take
            pay_date = dd["due"] + timedelta(days=rng.randint(*lag))
            pay_date = max(pay_date, dd["date"] + timedelta(days=7), date(YEAR, 1, 8))
            pay_date = min(pay_date, date(YEAR, 12, 30))
            while pay_date.weekday() in (4, 5):  # Fri/Sat weekend
                pay_date += timedelta(days=1) if pay_date < date(YEAR, 12, 30) else -1
            receipts[(ccode, pay_date)].append((dd["ref"], q2(take)))
    for (ccode, d), allocs in receipts.items():
        ev(d, 20, "AR_RCT", customer=ccode, allocs=allocs)

    # --- direct costs plan
    def cost_w(pcode, mi_noise):
        base = [0.65 * a + 0.35 / 12 for a in revw[pcode]]
        return [b * n for b, n in zip(base, mi_noise)]
    noise = {p: [rng.uniform(0.9, 1.1) for _ in months] for p in PROJECT_REVENUE}
    ap_plan = []
    def add_ap(key, scode, d, net, account, project=None, cc=None, desc="", kind="opex"):
        ap_plan.append(dict(key=key, supplier=scode, date=d, net=int(net), account=account, project=project, cc=cc,
                            desc=desc, kind=kind, vat_rate=D("0.15")))
    type_info = [(2, "5103", "S003", "Equipment hire and plant costs"), (3, "5104", "S004", "Freight and transportation"),
                 (4, "5105", None, "Subcontracted works")]
    for pcode, mat in COST_MATRIX.items():
        p = proj[pcode]
        w = cost_w(pcode, noise[pcode])
        for idx, acc, sc, desc in type_info:
            total = mat[idx]
            if pcode == "P25-001" and acc == "5103":
                total += 12000  # offset by a supplier debit note later in the year
            if total <= 0:
                continue
            scode = sc or SUB_SUPPLIER[pcode]
            for mi, amt in zip(months, spread(total, w, step=500)):
                if amt <= 0:
                    continue
                d = date(YEAR, mi, rng.randint(3, 24))
                add_ap(f"AP-{pcode}-{acc}-{mi}", scode, d, amt, acc, pcode, p.cost_center_code, f"{desc} - {p.name_en}", "direct")
    # materials: purchases per GL account/month, receipt split per item
    item_purch = {}
    issue_plan = []  # (date, sku, project, value)
    sku_info = {i[0]: i for i in INVENTORY}
    for sku, en, ar, unit, gl, ov, cv, price, issues in INVENTORY:
        tot_issue = sum(issues.values())
        item_purch[sku] = tot_issue + cv - ov
        for pcode, val in issues.items():
            w = cost_w(pcode, noise[pcode])
            for mi, amt in zip(months, spread(val, w, step=500)):
                if amt > 0:
                    issue_plan.append((date(YEAR, mi, 25), sku, pcode, amt))
    purch_by_gl_month = defaultdict(lambda: defaultdict(int))  # gl -> month -> {sku: value}
    for sku, total in item_purch.items():
        gl = sku_info[sku][4]
        mw = [0.0] * 12
        for (d, sk, pc, amt) in issue_plan:
            if sk == sku:
                mw[d.month - 1] += amt
        for mi, amt in zip(months, spread(total, mw, step=500)):
            if amt > 0:
                purch_by_gl_month[(gl, mi)][sku] = amt
    for (gl, mi), parts in purch_by_gl_month.items():
        add_ap(f"AP-MAT-{gl}-{mi}", MATERIAL_SUPPLIER[gl], date(YEAR, mi, rng.randint(5, 14)), sum(parts.values()), gl,
               None, "PRC", f"Materials purchases {gl}", "material")
        ap_plan[-1]["items"] = parts
    for (d, sku, pcode, amt) in issue_plan:
        ev(d, 15, "INV_ISSUE", sku=sku, project=pcode, value=amt)
    # opex purchases
    def monthly(key, scode, acc, total, desc, cc="ADM", seasonal=None, step=100):
        w = seasonal or [1] * 12
        for mi, amt in zip(months, spread(total, w, step=step)):
            if amt > 0:
                add_ap(f"AP-{key}-{mi}", scode, date(YEAR, mi, rng.randint(2, 20)), amt, acc, None, cc, desc)
    monthly("RENT", "S007", "6102", 300000, "Office and warehouse rent")
    monthly("UTIL", "S008", "6103", 80000, "Electricity, water and telecom", seasonal=[0.8, 0.8, 0.9, 1, 1.2, 1.4, 1.5, 1.5, 1.3, 1, 0.8, 0.8])
    monthly("IT", "S010", "6107", 130000, "IT support and subscriptions", step=50)
    monthly("REP", "S013", "6109", 100000, "Facilities repairs and maintenance", seasonal=[1, 0.6, 1.4, 0.8, 1, 1.2, 0.7, 1, 1.3, 0.8, 1, 1.2], step=100)
    monthly("OTH", "S018", "6110", 200000, "Stationery, supplies and sundry admin", step=100)
    for key, scode, acc, items_ in [
        ("PROF", "S009", "6104", [(3, 40000), (6, 20000), (9, 20000), (12, 30000)]),
        ("MKT", "S015", "6105", [(2, 15000), (4, 20000), (6, 15000), (9, 20000), (11, 30000)]),
        ("TRV", "S016", "6108", [(1, 8000), (3, 12000), (4, 9000), (6, 15000), (8, 6000), (9, 10000), (10, 12000), (11, 8000)]),
        ("INS", "S011", "1401", [(2, 100000), (8, 70000)]),
    ]:
        for mi, amt in items_:
            add_ap(f"AP-{key}-{mi}", scode, date(YEAR, mi, rng.randint(6, 18)), amt, acc, None, "ADM", f"{key} invoice")
    # capex invoices
    for (code, name, cat, cost, life, salv, cc, acq) in ASSET_ADDITIONS:
        add_ap(f"AP-CAPEX-{code}", "S014", acq, cost, cats[cat].cost_account, None, cc, f"Purchase of {name}", "capex")
    # --- VAT solver for Q4 so closing VAT payable = 180,000
    def qrange(q): return date(YEAR, 3 * q - 2, 1), eom(YEAR, 3 * q)
    def out_vat(q):
        a, b = qrange(q)
        return (sum(D(r["net"]) * D("0.15") for r in ar_plan if a <= r["date"] <= b)
                - sum(D(c["net"]) * D("0.15") for c in cn_plan if a <= c["date"] <= b))
    def in_vat(q):
        a, b = qrange(q)
        v = sum(D(r["net"]) * D("0.15") for r in ap_plan if a <= r["date"] <= b)
        if a <= date(YEAR, 9, 12) <= b:
            v -= D(12000) * D("0.15")
        return v
    cum = D("0")  # opening 150,000 is paid on 30 Jan
    for q in (1, 2, 3):
        cum += out_vat(q) - in_vat(q)
        if cum > 0:
            cum = D("0")
    carry = cum  # negative = VAT receivable carried into Q4
    q4_aps = [r for r in ap_plan if r["date"] >= date(YEAR, 10, 1)]
    q4_in = in_vat(4)
    need_reduce = q4_in - (out_vat(4) + carry - D("180000"))
    assert need_reduce >= 0, f"Q4 input VAT too low: {need_reduce}"
    for r in sorted([x for x in q4_aps if x["account"] in ("5104", "5105")], key=lambda x: (-x["net"], x["date"])):
        full = D(r["net"]) * D("0.15")
        if need_reduce <= 0:
            break
        cut = min(full, need_reduce)
        r["vat_override"] = q2(full - cut)
        need_reduce -= cut
    assert need_reduce == 0, f"Could not reach target VAT: {need_reduce}"
    for r in ap_plan:
        ev(r["date"], 12, "AP_INV", rec=r)
    # debit note against the biggest P25-001 equipment invoice in August
    dn_target = [r for r in ap_plan if r["key"].startswith("AP-P25-001-5103-8")][0]
    ev(date(YEAR, 9, 12), 13, "AP_DN", invoice=dn_target["key"], net=12000)

    # --- AP payments plan (FIFO per supplier toward closing target)
    sup_docs = defaultdict(list)
    for name, d in ap_docs.items():
        sup_docs[next(c for c, x in sup.items() if x.id == d.supplier_id)].append(
            dict(ref=("open", name), date=d.date, due=d.due_date, open=d.gross))
    for r in ap_plan:
        vat = r.get("vat_override", q2(D(r["net"]) * D("0.15")))
        gross = q2(D(r["net"]) + vat)
        r["vat"], r["gross"] = vat, gross
        r["due"] = r["date"] + timedelta(days=sup[r["supplier"]].terms_days)
        sup_docs[r["supplier"]].append(dict(ref=("plan", r["key"]), date=r["date"], due=r["due"], open=gross))
    dn_gross = q2(D(12000) * D("1.15"))
    for dd in sup_docs[dn_target["supplier"]]:
        if dd["ref"] == ("plan", dn_target["key"]):
            dd["open"] = q2(dd["open"] - dn_gross)
    targets = _ap_targets(sup_docs, 1450000)
    run_days = (10, 25)
    pay_groups = defaultdict(list)
    for scode, docs in sup_docs.items():
        docs.sort(key=lambda x: x["date"])
        avail = sum(d["open"] for d in docs)
        collect = avail - D(targets[scode])
        for dd in docs:
            if collect <= 0:
                break
            take = min(dd["open"], collect)
            collect -= take
            due = dd["due"] + timedelta(days=rng.randint(8, 25))
            # snap to payment run day
            d = due
            for _ in range(40):
                if d.day in run_days and d.weekday() not in (4, 5):
                    break
                d += timedelta(days=1)
            d = max(d, dd["date"] + timedelta(days=3), date(YEAR, 1, 10))
            d = min(d, date(YEAR, 12, 25))
            pay_groups[(scode, d)].append((dd["ref"], q2(take)))
    for (scode, d), allocs in pay_groups.items():
        ev(d, 21, "AP_PAY", supplier=scode, allocs=allocs)

    # --- payroll, accrual settlements, tax, loans, fixed events
    lab_w = {p: cost_w(p, noise[p]) for p in PROJECT_REVENUE}
    labor = {p: spread(COST_MATRIX[p][1], lab_w[p], step=100) for p in PROJECT_REVENUE}
    admin_pay = spread(970000, [1] * 12, step=100)
    for mi in months:
        lines = []
        for pcode in PROJECT_REVENUE:
            if labor[pcode][mi - 1]:
                lines.append({"account": "5102", "amount": labor[pcode][mi - 1], "project_id": proj[pcode].id,
                              "cost_center": proj[pcode].cost_center_code, "description": f"Direct labor {pcode}"})
        lines.append({"account": "6101", "amount": admin_pay[mi - 1], "cost_center": "ADM", "description": "Administrative payroll"})
        ev(date(YEAR, mi, 27), 30, "PAYROLL", lines=lines, label=f"Payroll {YEAR}-{mi:02d}")
    ev(date(YEAR, 1, 28), 31, "ACCR_SETTLE", amount=255000)
    ev(date(YEAR, 4, 15), 31, "ZAKAT_PAY", amount=45000)
    for mi in months:
        ev(date(YEAR, mi, 5), 32, "LOAN_PAY", account="2401", amount=5000, label="Term Loan A installment")
    for mi in (3, 6, 9, 12):
        ev(date(YEAR, mi, 20), 32, "LOAN_PAY", account="2402", amount=10000, label="Term Loan B installment")
    bc = spread(25000, [1] * 12, step=1)
    for mi in months:
        ev(date(YEAR, mi, 26), 33, "BANK_CHARGE", amount=bc[mi - 1])
    for mi in (3, 6, 9, 12):
        ev(date(YEAR, mi, 18), 33, "FACILITY_FEE", amount=7500)
    for d, label, qs in [(date(YEAR, 1, 30), "Settle opening VAT balance", None), (date(YEAR, 4, 30), "Q1", (1, 3)),
                         (date(YEAR, 7, 30), "Q2", (4, 6)), (date(YEAR, 10, 30), "Q3", (7, 9))]:
        ev(d, 34, "VAT_SETTLE", label=label, quarter=qs)
    # recurring entries
    rec_ins = m.RecurringEntry(name="INS-AMORT", description="Monthly amortisation of prepaid insurance", day=28,
                               start_date=date(YEAR, 1, 1), end_date=date(YEAR, 12, 31),
                               lines_json=json.dumps([{"account": "6106", "debit": 10000, "cost_center": "ADM"},
                                                      {"account": "1401", "credit": 10000}]))
    rec_int = m.RecurringEntry(name="LOAN-PROFIT", description="Monthly loan profit payment", day=28,
                               start_date=date(YEAR, 1, 1), end_date=date(YEAR, 12, 31),
                               lines_json=json.dumps([{"account": "8101", "debit": 8750},
                                                      {"account": "1102", "credit": 8750, "bank_account_id": bank_r.id}]))
    s.add_all([rec_ins, rec_int]); s.flush()
    # --- revolving Murabaha working-capital facility: draws and repayments net to zero over the year
    for dd, amt in [(date(YEAR, 2, 3), 400000), (date(YEAR, 3, 3), 250000), (date(YEAR, 5, 5), 400000),
                    (date(YEAR, 7, 3), 250000), (date(YEAR, 11, 3), 150000)]:
        ev(dd, 15, "RV_DRAW", amount=amt)
    for dd, amt in [(date(YEAR, 9, 25), 250000), (date(YEAR, 10, 24), 500000), (date(YEAR, 11, 29), 350000),
                    (date(YEAR, 12, 31), 350000)]:
        ev(dd, 50, "RV_REPAY", amount=amt)
    for mi in months:
        ev(date(YEAR, mi, 28), 40, "RECURRING", rid=rec_ins.id, month=mi)
        ev(date(YEAR, mi, 28), 40, "RECURRING", rid=rec_int.id, month=mi)
        ev(eom(YEAR, mi), 90, "DEPRECIATION", month=mi)
        for sd in (7, 10, 14, 21, 25, 27):
            ev(date(YEAR, mi, sd), 20, "SWEEP", month=mi)
        ev(eom(YEAR, mi), 20, "SWEEP", month=mi)
    ev(date(YEAR, 12, 31), 85, "YEAR_END_ACCRUALS")

    # ================================================================ execute in date order
    events.sort(key=lambda e: (e[0], e[1]))
    docs_by_key = {}
    balances = defaultdict(lambda: D("0"))
    balances.update({"1101": D(10000), "1102": D(400000), "1103": D(90000)})
    min_bal = {"1102": (D("1e12"), None), "1103": (D("1e12"), None)}
    def track(entry):
        for l in entry.lines:
            code = l.account.code
            if code in ("1101", "1102", "1103"):
                balances[code] += l.debit - l.credit
                if code in min_bal and balances[code] < min_bal[code][0]:
                    min_bal[code] = (balances[code], entry.date)
    def getdoc(ref):
        kind, key = ref
        return ar_docs.get(key) if kind == "open" and key.startswith("INV") else (
            ap_docs.get(key) if kind == "open" else docs_by_key[key])

    def post(fn, *a, **kw):
        e = fn(*a, **kw)
        return e
    for d, order, kind, p in events:
        if kind == "AR_INV":
            r = p["rec"]
            doc = svc.post_ar_invoice(s, customer_id=cust[r["customer"]].id, date=d, net=r["net"], revenue_account=r["account"],
                                      project_id=proj[r["project"]].id, cost_center=r["cc"],
                                      description=f"Progress billing - {proj[r['project']].name_en}", _cache=cache, _cc_cache=cc_cache)
            docs_by_key[r["key"]] = doc
            track(s.get(m.JournalEntry, doc.entry_id))
        elif kind == "AR_CN":
            r = p["rec"]
            cn = svc.post_ar_credit_note(s, invoice=docs_by_key[r["invoice"]], date=d, net=r["net"],
                                         description="Credit note - scope variation / retention adjustment")
            docs_by_key[r["key"]] = cn
        elif kind == "AR_RCT":
            allocs = [(getdoc(ref), amt) for ref, amt in p["allocs"]]
            pay = svc.post_receipt(s, customer_id=cust[p["customer"]].id, date=d, allocations=allocs, bank_account_id=bank_s.id)
            track(s.get(m.JournalEntry, pay.entry_id))
        elif kind == "AP_INV":
            r = p["rec"]
            doc = svc.post_ap_invoice(s, supplier_id=sup[r["supplier"]].id, date=d, net=r["net"], debit_account=r["account"],
                                      project_id=proj[r["project"]].id if r["project"] else None, cost_center=r["cc"],
                                      description=r["desc"], vat=r["vat"], _cache=cache, _cc_cache=cc_cache)
            docs_by_key[r["key"]] = doc
            if r["kind"] == "material":
                for sku, val in r["items"].items():
                    s.add(m.InventoryMovement(item_id=items[sku].id, date=d, kind="RECEIPT",
                                              qty=round(val / sku_info[sku][7], 3), value=q2(val), entry_id=doc.entry_id,
                                              reference=doc.number))
            if r["kind"] == "capex":
                pass
        elif kind == "AP_DN":
            inv = docs_by_key[p["invoice"]]
            dn = svc.post_ap_debit_note(s, invoice=inv, date=d, net=p["net"], description="Debit note - rental credit for downtime")
            docs_by_key["DN-1"] = dn
        elif kind == "AP_PAY":
            allocs = [(getdoc(ref), amt) for ref, amt in p["allocs"]]
            pay = svc.post_ap_payment(s, supplier_id=sup[p["supplier"]].id, date=d, allocations=allocs, bank_account_id=bank_r.id)
            track(s.get(m.JournalEntry, pay.entry_id))
        elif kind == "INV_ISSUE":
            it = items[p["sku"]]
            pc = proj[p["project"]]
            svc.post_inventory_issue(s, item=it, date=d, qty=round(p["value"] / sku_info[p["sku"]][7], 3), value=p["value"],
                                     project_id=pc.id, cost_center=pc.cost_center_code)
        elif kind == "PAYROLL":
            e = svc.post_payroll(s, date=d, lines=p["lines"], bank_account_id=bank_r.id, description=p["label"])
            track(e)
        elif kind == "ACCR_SETTLE":
            e = create_entry(s, date=d, description="Settlement of opening accrued expenses", user="system", source="PAYMENT", post=True,
                             lines=[{"account": "2103", "debit": 100000}, {"account": "2112", "debit": 30000},
                                    {"account": "2113", "debit": 30000}, {"account": "2111", "debit": 15000},
                                    {"account": "2115", "debit": 80000},
                                    {"account": "1102", "credit": 255000, "bank_account_id": bank_r.id}])
            track(e)
        elif kind == "ZAKAT_PAY":
            e = create_entry(s, date=d, description="Zakat payment for FY2024 (settles opening provision)", user="system", source="PAYMENT", post=True,
                             lines=[{"account": "2301", "debit": p["amount"]},
                                    {"account": "1102", "credit": p["amount"], "bank_account_id": bank_r.id}])
            track(e)
        elif kind == "LOAN_PAY":
            e = create_entry(s, date=d, description=p["label"], user="system", source="LOAN", post=True,
                             lines=[{"account": p["account"], "debit": p["amount"]},
                                    {"account": "1102", "credit": p["amount"], "bank_account_id": bank_r.id}])
            track(e)
        elif kind == "RV_DRAW":
            e = create_entry(s, date=d, description="Drawdown on revolving Murabaha working-capital facility",
                             user="system", source="FACILITY", post=True,
                             lines=[{"account": "1102", "debit": p["amount"], "bank_account_id": bank_r.id},
                                    {"account": "2403", "credit": p["amount"]}])
            track(e)
        elif kind == "RV_REPAY":
            e = create_entry(s, date=d, description="Repayment of revolving Murabaha facility",
                             user="system", source="FACILITY", post=True,
                             lines=[{"account": "2403", "debit": p["amount"]},
                                    {"account": "1102", "credit": p["amount"], "bank_account_id": bank_r.id}])
            track(e)
        elif kind == "BANK_CHARGE":
            e = create_entry(s, date=d, description="Bank charges", user="system", source="BANK", post=True,
                             lines=[{"account": "8102", "debit": p["amount"], "cost_center": "ADM"},
                                    {"account": "1102", "credit": p["amount"], "bank_account_id": bank_r.id}])
            track(e)
        elif kind == "FACILITY_FEE":
            e = create_entry(s, date=d, description="Letters of guarantee and facility fees (quarterly)", user="system", source="BANK", post=True,
                             lines=[{"account": "8103", "debit": p["amount"], "cost_center": "ADM"},
                                    {"account": "1102", "credit": p["amount"], "bank_account_id": bank_r.id}])
            track(e)
        elif kind == "VAT_SETTLE":
            if p["quarter"] is None:
                out_amt, in_amt, net_pay = D("150000"), D("0"), D("150000")
            else:
                en = eom(YEAR, p["quarter"][1])
                def bal(code, side):
                    col_a, col_b = (m.JournalLine.credit, m.JournalLine.debit) if side == "c" else (m.JournalLine.debit, m.JournalLine.credit)
                    return D(s.execute(select(type_coerce(func.coalesce(func.sum(col_a - col_b), 0), m.Money)).join(m.JournalEntry).join(m.Account)
                                       .where(m.Account.code == code, m.JournalEntry.date <= en,
                                              m.JournalEntry.status == "POSTED")).scalar() or 0)
                out_amt, in_amt = bal("2201", "c"), bal("1404", "d")
                net_pay = out_amt - in_amt
                if net_pay <= 0:  # VAT receivable: offset only, carried forward
                    in_amt, net_pay = out_amt, D("0")
            lines = [{"account": "2201", "debit": out_amt}]
            if in_amt:
                lines.append({"account": "1404", "credit": in_amt})
            if net_pay:
                lines.append({"account": "1102", "credit": net_pay, "bank_account_id": bank_r.id})
            e = create_entry(s, date=d, description=f"VAT return settlement with ZATCA - {p['label']}", user="system", source="VAT", post=True, lines=lines)
            track(e)
        elif kind == "RECURRING":
            e = svc.run_recurring(s, s.get(m.RecurringEntry, p["rid"]), YEAR, p["month"])
            if e:
                track(e)
        elif kind == "DEPRECIATION":
            svc.run_depreciation(s, YEAR, p["month"])
        elif kind == "YEAR_END_ACCRUALS":
            e = create_entry(s, date=d, description="Year-end accruals and Zakat provision 31 Dec 2025", user="system", entry_type="ADJUSTING",
                             source="ACCRUAL", post=True,
                             lines=[{"account": "6101", "debit": 130000, "cost_center": "ADM", "description": "Accrued salaries, leave and EOSB"},
                                    {"account": "6103", "debit": 40000, "cost_center": "ADM"},
                                    {"account": "6104", "debit": 40000, "cost_center": "ADM"},
                                    {"account": "8101", "debit": 30000}, {"account": "8103", "debit": 60000},
                                    {"account": "9101", "debit": 50000, "description": "Zakat provision FY2025 (accounting estimate)"},
                                    {"account": "2103", "credit": 130000}, {"account": "2112", "credit": 40000},
                                    {"account": "2113", "credit": 40000}, {"account": "2111", "credit": 30000},
                                    {"account": "2115", "credit": 60000}, {"account": "2301", "credit": 50000}])
        elif kind == "SWEEP":
            bal = s.execute(select(type_coerce(func.coalesce(func.sum(m.JournalLine.debit - m.JournalLine.credit), 0), m.Money)).join(m.Account).join(m.JournalEntry)
                            .where(m.Account.code == "1103", m.JournalEntry.date <= d, m.JournalEntry.status == "POSTED")).scalar()
            amt = D(bal) - D("50000")
            if amt > 0:
                e = svc.post_bank_transfer(s, date=d, from_bank_id=bank_s.id, to_bank_id=bank_r.id, amount=amt,
                                           description="Month-end sweep")
                track(e)
    s.flush()

    # ================================================================ static planning data
    _seed_banking(s, bank_r, bank_s)
    _seed_budget(s)
    for k, v in PRIOR_YEAR_2024.items():
        s.add(m.PriorYearFigure(year=2024, key=k, value=v))
    for key, en, ar, g, ratio, og in [("BASE", "Base Case", "الحالة الأساسية", 0.10, 0.675, 0.05),
                                      ("OPTIMISTIC", "Optimistic Case", "الحالة المتفائلة", 0.18, 0.64, 0.04),
                                      ("PESSIMISTIC", "Pessimistic Case", "الحالة المتشائمة", -0.05, 0.72, 0.08)]:
        s.add(m.ScenarioAssumption(key=key, name_en=en, name_ar=ar, revenue_growth=g, direct_cost_ratio=ratio, opex_growth=og,
                                   depreciation=300000, finance_costs=250000, zakat_rate_on_profit=50000 / 950000))
    s.add(m.Loan(name="Term Loan A", lender="Al-Rajhi Bank (demo)", gl_code="2401", original_principal=1200000,
                 opening_balance=900000, rate=0.0925, installment=5000, frequency_months=1, first_installment=date(2025, 1, 5)))
    s.add(m.Loan(name="Term Loan B", lender="Saudi National Bank (demo)", gl_code="2402", original_principal=800000,
                 opening_balance=520000, rate=0.0950, installment=10000, frequency_months=3, first_installment=date(2025, 3, 20)))
    for name, lender, lim, drawn, rate, exp, kind in [
            ("Letters of Guarantee Line", "Al-Rajhi Bank (demo)", 3000000, 1100000, 0.0100, date(2026, 6, 30), "LG"),
            ("Revolving Murabaha", "Saudi National Bank (demo)", 1500000, 0, 0.0850, date(2026, 3, 31), "REVOLVING"),
            ("Letters of Credit Line", "Al-Rajhi Bank (demo)", 2000000, 400000, 0.0120, date(2026, 9, 30), "LC")]:
        s.add(m.Facility(name=name, lender=lender, limit=lim, drawn=drawn, rate=rate, expiry=exp, kind=kind))
    audit(s, "system", "SEED", "Database", "FY2025", {"events": len(events)})
    s.commit()
    if verbose:
        print(f"Seeded {len(events)} events. Min Al-Rajhi balance {min_bal['1102']}, SNB {min_bal['1103']}")
    # post the year-end closing entry (FY result to retained earnings)
    close_fiscal_year(s, YEAR, "finance.manager")

    # lock closed periods Jan-Sep 2025 (period locking demo)
    for mi in range(1, 10):
        lock_period(s, YEAR, mi, "finance.manager")
    s.commit()
    from .p2.seed import seed_phase2
    seed_phase2(s)
    s.commit()
    # Phase 3 (v2.1.0): migration 002 (tables, DB guards, accounts) and configurable tax defaults
    from .p2 import migrate as _mig
    _mig.apply(s)
    from .p3 import tax as _tax
    _tax.seed_defaults(s)
    s.commit()
    s.close()


# ------------------------------------------------------------------------------------ helpers
def _solve_life_factor():
    """Scale nominal lives so opening assets' depreciation is ~SAR 277k a year; plug asset closes the gap exactly."""
    from .seed_data import OPENING_ASSETS
    def total(f):
        t = D("0")
        for (code, name, cat, cost, accum, life, salv, cc, acq) in OPENING_ASSETS:
            if code == PLUG_CODE:
                continue
            lm = max(12, int(round(life * 12 * f)))
            t += q2((D(cost) - q2(D(cost) * D(str(salv)))) / lm) * 12
        return t
    lo, hi = 0.5, 3.0
    for _ in range(40):
        mid = (lo + hi) / 2
        if total(mid) > D("255000"):
            lo = mid
        else:
            hi = mid
    return round(hi, 3)


PLUG_CODE = "FA-0003"


def _plug_depreciation(assets, year, target):
    """Make FY depreciation equal `target` exactly by choosing the salvage value of one large asset (tower crane).
    This is a parameter of the demonstration register, documented in docs/DATASET.md."""
    plug = next(a for a in assets if a.code == PLUG_CODE)
    others_open = [a for a in assets if a.code != PLUG_CODE]
    def months_in_year(a):
        if a.acquisition_date.year < year:
            return 12
        return 12 - a.acquisition_date.month
    def m_amt(a): return q2((a.cost - a.salvage) / a.life_months)
    # search tiny salvage offsets on furniture/IT additions so the remainder divides by 12 cents
    it, fur = next(a for a in assets if a.code == "FA-0016"), next(a for a in assets if a.code == "FA-0017")
    for ofs_a in range(0, 12):
        for ofs_b in range(0, 12):
            it.salvage = D("0.00") + D(ofs_a) / 100 * it.life_months
            fur.salvage = D("0.00") + D(ofs_b) / 100 * fur.life_months
            total_c = sum(int(m_amt(a) * 100) * months_in_year(a) for a in others_open)
            need_c = int(target * 100) - total_c
            if need_c % 12 == 0 and need_c > 0:
                plug_m = D(need_c // 12) / 100
                plug.salvage = q2(plug.cost - plug_m * plug.life_months)
                if 0 <= plug.salvage < plug.cost and m_amt(plug) == plug_m:
                    return
    raise RuntimeError("Could not tune depreciation plug")


def _ap_targets(sup_docs, total):
    """Closing payables target per supplier: proportional to invoices raised in the last 'terms + 20' days."""
    raw = {}
    for scode, docs in sup_docs.items():
        avail = sum(d["open"] for d in docs)
        window = timedelta(days=60)
        recent = sum(d["open"] for d in docs if d["date"] >= date(YEAR, 12, 31) - window)
        raw[scode] = min(recent, avail)
    sc = total / float(sum(raw.values()) or 1)
    tg = {k: int(float(v) * sc // 100 * 100) for k, v in raw.items()}
    # remainder to largest supplier with headroom
    rem = total - sum(tg.values())
    for k in sorted(tg, key=lambda x: -tg[x]):
        avail = int(sum(d["open"] for d in sup_docs[k]))
        add = min(rem, avail - tg[k])
        tg[k] += add
        rem -= add
        if rem == 0:
            break
    assert rem == 0, rem
    for k, v in tg.items():
        assert v <= sum(d["open"] for d in sup_docs[k]), k
    return tg


def _seed_banking(s, bank_r, bank_s):
    """Create bank statement lines from cash journal lines. Items in the last 3 days of the year are not yet on the
    statement (deposits in transit / outstanding payments), so the bank reconciliation has real reconciling items."""
    rng = random.Random(7)
    cutoff = date(2025, 12, 28)
    for ba in (bank_r, bank_s):
        rows = s.execute(select(m.JournalLine, m.JournalEntry).join(m.JournalEntry).join(m.Account)
                         .where(m.Account.code == ba.gl_code, m.JournalEntry.status == "POSTED",
                                m.JournalEntry.entry_type != "OPENING").order_by(m.JournalEntry.date)).all()
        for jl, je in rows:
            if je.date > cutoff:
                continue
            amt = jl.debit - jl.credit
            d = je.date + timedelta(days=rng.randint(0, 2))
            if d > date(2025, 12, 31):
                continue
            s.add(m.BankStatementLine(bank_account_id=ba.id, date=d, description=je.description[:190], amount=amt,
                                      reference=je.ref, journal_line_id=jl.id, matched=True))


def _seed_budget(s):
    """Approved FY2025 budget (management input). Built from actual account profiles with account-level
    optimism/pessimism factors so Actual vs Budget shows realistic variances."""
    factors = {"4101": 1.04, "4102": 0.98, "4103": 1.10, "4104": 1.00, "4105": 1.00,
               "5101": 0.97, "5102": 0.98, "5103": 0.95, "5104": 1.02, "5105": 1.06,
               "6101": 0.99, "6102": 1.00, "6103": 0.96, "6104": 0.95, "6105": 1.05, "6106": 1.00,
               "6107": 1.04, "6108": 1.10, "6109": 0.92, "6110": 0.97, "6901": 1.00,
               "8101": 0.98, "8102": 1.00, "8103": 0.94, "9101": 1.00}
    rows = s.execute(select(m.Account.code, func.extract("month", m.JournalEntry.date),
                            type_coerce(func.sum(m.JournalLine.debit - m.JournalLine.credit), Money))
                     .join(m.JournalLine, m.JournalLine.account_id == m.Account.id)
                     .join(m.JournalEntry, m.JournalEntry.id == m.JournalLine.entry_id)
                     .where(m.JournalEntry.status == "POSTED", m.Account.code.in_(list(factors)),
                            m.JournalEntry.entry_type != "OPENING")
                     .group_by(m.Account.code, func.extract("month", m.JournalEntry.date))).all()
    by_acc = defaultdict(lambda: [D("0")] * 12)
    for code, mo, bal in rows:
        by_acc[code][int(mo) - 1] += bal
    for code, arr in by_acc.items():
        sign = -1 if code.startswith("4") else 1
        total = abs(sum(arr))
        budget_total = int(round(float(total) * factors[code] / 1000.0)) * 1000
        wts = [float(abs(x)) + float(total) / 24 for x in arr]  # smoothed seasonality
        for mi, amt in enumerate(spread(budget_total, wts, step=100), 1):
            s.add(m.Budget(year=2025, month=mi, account_code=code, amount=amt))


if __name__ == "__main__":
    seed(reset="--reset" in sys.argv)
