"""Demo environment generator (v2.2.0).

Builds five FICTIONAL companies, each in its OWN database, never in the production/working database.
Every record is invented. The label below is stored in the database and shown by the API and the UI.

    ALFA_DEMO_ENV=1 python -m app.p4.demo --dir ./demo_data            (SQLite, one file per company)
    ALFA_DEMO_ENV=1 DEMO_DATABASE_URL=postgresql://u:p@host/alfa_demo python -m app.p4.demo
        (PostgreSQL: databases alfa_demo_manufacturing ... must already exist)

Safety: refuses to run without ALFA_DEMO_ENV=1 and refuses a target equal to DATABASE_URL.
"""
import os
import random
import sys
from datetime import date

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

DEMO_LABEL = "DEMO DATA – NOT REAL COMPANY FINANCIAL INFORMATION"
DEMO_LABEL_AR = "بيانات تجريبية – ليست معلومات مالية حقيقية لأي شركة"
YEAR = 2025
DEMO_VAT = 0.15      # demo assumption only; real rates come from the tax rate register and must be verified

COMPANIES = {
    "manufacturing": ("Alfa Manufacturing", "ألفا للتصنيع", "4101", "5101", 9_000_000),
    "contracting": ("Alfa Contracting", "ألفا للمقاولات", "4101", "5105", 14_000_000),
    "trading": ("Alfa Trading", "ألفا للتجارة", "4103", "5101", 11_000_000),
    "logistics": ("Alfa Logistics", "ألفا للخدمات اللوجستية", "4104", "5104", 7_000_000),
    "catering": ("Alfa Catering", "ألفا للإعاشة", "4102", "5116", 5_000_000),
}


def _target(key, base_url, out_dir):
    if base_url:
        return base_url.rsplit("/", 1)[0] + "/alfa_demo_" + key
    os.makedirs(out_dir, exist_ok=True)
    return "sqlite:///" + os.path.abspath(os.path.join(out_dir, "alfa_demo_%s.db" % key))


def build(key, url):
    if os.getenv("ALFA_DEMO_ENV") != "1":
        raise SystemExit("Refusing: set ALFA_DEMO_ENV=1 to build demo data")
    if url == os.getenv("DATABASE_URL"):
        raise SystemExit("Refusing: demo target equals DATABASE_URL")
    from .. import models as m
    from ..accounting import create_entry
    from ..db import Base
    from ..seed import ALL_ACCOUNTS, COST_CENTERS
    from ..coa import normal_side
    from ..security import hash_password
    from . import models as t4  # noqa: F401
    from . import rbac

    en, ar, rev, cost, scale = COMPANIES[key]
    kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    eng = create_engine(url, future=True, **kw)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    s = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False, future=True)()
    rng = random.Random("alfa-demo-" + key)
    pw = os.getenv("ALFA_DEMO_PASSWORD") or "Demo@2025!"
    for u, uen, uar, role in [("admin", "Demo Administrator", "مدير تجريبي", "SYSTEM_ADMIN")]:
        s.add(m.User(username=u, full_name=uen, full_name_ar=uar, role=role, password_hash=hash_password(pw)))
    for code, aen, aar, typ, sub in ALL_ACCOUNTS:
        s.add(m.Account(code=code, name_en=aen, name_ar=aar, type=typ, subtype=sub, normal_side=normal_side(typ, sub),
                        is_control="AR" if code == "1201" else ("AP" if code == "2101" else None)))
    for c, cen, car in COST_CENTERS:
        s.add(m.CostCenter(code=c, name_en=cen, name_ar=car))
    for mth in range(1, 13):
        s.add(m.Period(year=YEAR, month=mth, locked=False))
    s.flush()
    custs = []
    for i in range(1, 6):
        c = m.Customer(code="C%03d" % i, name_en="%s Customer %d (demo)" % (en, i), name_ar="عميل تجريبي %d" % i, city="Riyadh", credit_limit=scale // 5, terms_days=30)
        s.add(c); custs.append(c)
    sups = []
    for i in range(1, 5):
        x = m.Supplier(code="S%03d" % i, name_en="%s Supplier %d (demo)" % (en, i), name_ar="مورد تجريبي %d" % i, city="Jeddah", terms_days=30, category="GENERAL")
        s.add(x); sups.append(x)
    s.add(m.Project(code="DP-" + key[:3].upper(), name_en=en + " Demo Project", name_ar="مشروع تجريبي", activity=key.upper(), revenue_account=rev,
                    contract_value=scale // 2, budget_cost=scale // 3, start_date=date(YEAR, 1, 1), end_date=date(YEAR, 12, 31)))
    s.add(m.BankAccount(code="BA-01", name=en + " Operating Account (demo)", bank="Demo Bank", gl_code="1102", kind="BANK"))
    for i in range(1, 9):
        s.add(t4.Employee(code="E%03d" % i, name_en="Demo Employee %d" % i, name_ar="موظف تجريبي %d" % i, department="OPS" if i > 2 else "FIN",
                          basic=rng.randrange(4000, 12000, 500), housing=1500, other_allow=500))
    s.add(m.InventoryItem(sku="DEMO-01", name_en="Demo stock item", name_ar="صنف مخزون تجريبي", unit="EA", gl_code="1304"))
    s.flush()

    def je(d, desc, lines, ref):
        create_entry(s, date=d, description=desc, lines=lines, user="demo.generator", entry_type="GENERAL", source="DEMO", source_ref=ref, post=True)

    je(date(YEAR, 1, 1), "Opening capital (demo)", [dict(account="1102", debit=scale), dict(account="3101", credit=scale)], "OPEN")
    for mo in range(1, 13):
        d = date(YEAR, mo, 28)
        c = custs[mo % len(custs)]
        sup = sups[mo % len(sups)]
        net = round(scale / 12 * rng.uniform(0.8, 1.2), 2)
        vat = round(net * DEMO_VAT, 2)
        je(d, "Demo sales invoice", [dict(account="1201", debit=round(net + vat, 2), customer_id=c.id), dict(account=rev, credit=net), dict(account="2201", credit=vat)], "S%02d" % mo)
        je(d, "Demo collection", [dict(account="1102", debit=round((net + vat) * 0.9, 2)), dict(account="1201", credit=round((net + vat) * 0.9, 2), customer_id=c.id)], "C%02d" % mo)
        pnet = round(net * 0.55, 2)
        pvat = round(pnet * DEMO_VAT, 2)
        je(d, "Demo purchase", [dict(account=cost, debit=pnet), dict(account="1404", debit=pvat), dict(account="2101", credit=round(pnet + pvat, 2), supplier_id=sup.id)], "P%02d" % mo)
        je(d, "Demo supplier payment", [dict(account="2101", debit=round((pnet + pvat) * 0.8, 2), supplier_id=sup.id), dict(account="1102", credit=round((pnet + pvat) * 0.8, 2))], "PP%02d" % mo)
        pay = round(scale * 0.02, 2)
        je(d, "Demo payroll", [dict(account="6101", debit=pay), dict(account="1102", credit=pay)], "PR%02d" % mo)
        je(d, "Demo rent", [dict(account="6102", debit=round(scale * 0.004, 2)), dict(account="1102", credit=round(scale * 0.004, 2))], "R%02d" % mo)
    for mo in range(1, 13):
        s.add(m.Budget(year=YEAR, month=mo, account_code=rev, cost_center_code=None, amount=round(scale / 12, 2)))
    s.flush()
    # label row lives in the audit log so every consumer can read it from the database itself
    from ..accounting import audit
    audit(s, "demo.generator", "DEMO_LABEL", "Company", en, DEMO_LABEL)
    s.commit()
    n = s.execute(select(func.count()).select_from(m.JournalEntry)).scalar()
    s.close()
    return dict(company=en, url=url, entries=n)


def main(argv=None):
    argv = argv or sys.argv[1:]
    out_dir = "./demo_data"
    if "--dir" in argv:
        out_dir = argv[argv.index("--dir") + 1]
    base = os.getenv("DEMO_DATABASE_URL")
    keys = list(COMPANIES) if "--company" not in argv else [argv[argv.index("--company") + 1]]
    for k in keys:
        r = build(k, _target(k, base, out_dir))
        print("%s | %s | %d entries | %s" % (r["company"], r["url"], r["entries"], DEMO_LABEL))


if __name__ == "__main__":
    main()
