"""Module L: analytics layer. A star schema loaded by a full-refresh ETL from POSTED journal lines,
with validation checks and Power BI friendly views (v_pbi_*). Run: python -m app.p3.dw
Scheduling: this module provides refresh_if_stale() and a CLI; run it from cron/systemd/CI
(see docs/DEPLOYMENT_GUIDE.md). There is no built-in daemon scheduler."""
import json
import sys
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select, text

from .. import models as m
from ..p2 import models as p2m
from . import kpi, models as t

D = Decimal

VIEWS = {
    "v_pbi_gl": """CREATE VIEW v_pbi_gl AS SELECT f.entry_ref, d.date, d.year, d.quarter, d.month, a.code AS account_code, a.name_en, a.name_ar,
        a.type AS account_type, a.subtype, f.debit/100.0 AS debit, f.credit/100.0 AS credit, (f.debit-f.credit)/100.0 AS net
        FROM dw_fact_gl f JOIN dw_dim_date d ON d.date_key=f.date_key JOIN dw_dim_account a ON a.account_key=f.account_key""",
    "v_pbi_trial_balance": """CREATE VIEW v_pbi_trial_balance AS SELECT d.year, a.code AS account_code, a.name_en, a.type AS account_type,
        SUM(f.debit)/100.0 AS debit, SUM(f.credit)/100.0 AS credit, SUM(f.debit-f.credit)/100.0 AS balance
        FROM dw_fact_gl f JOIN dw_dim_date d ON d.date_key=f.date_key JOIN dw_dim_account a ON a.account_key=f.account_key
        GROUP BY d.year, a.code, a.name_en, a.type""",
    "v_pbi_income_statement": """CREATE VIEW v_pbi_income_statement AS SELECT d.year, d.month, a.type AS account_type, a.subtype,
        SUM(f.credit-f.debit)/100.0 AS amount FROM dw_fact_gl f JOIN dw_dim_date d ON d.date_key=f.date_key
        JOIN dw_dim_account a ON a.account_key=f.account_key
        WHERE a.type IN ('REVENUE','COST_OF_REVENUE','OPEX','OTHER_INCOME','FINANCE_COST','ZAKAT_TAX')
        GROUP BY d.year, d.month, a.type, a.subtype""",
    "v_pbi_kpi": "CREATE VIEW v_pbi_kpi AS SELECT year, kpi, value, scope FROM dw_fact_kpi",
}


def _drop_views(session):
    for v in VIEWS:
        session.execute(text("DROP VIEW IF EXISTS %s" % v))


def create_views(session):
    _drop_views(session)
    for sql in VIEWS.values():
        session.execute(text(sql))


def run_etl(session, years=None):
    run = t.EtlRun(status="RUNNING")
    session.add(run)
    session.flush()
    try:
        _drop_views(session)
        for model in (t.FactGL, t.FactKpi, t.DimDate, t.DimAccount, t.DimEntity, t.DimParty):
            session.execute(delete(model))
        accs = session.execute(select(m.Account)).scalars().all()
        akey = {}
        for a in accs:
            session.add(t.DimAccount(account_key=a.id, code=a.code, name_en=a.name_en, name_ar=a.name_ar, type=a.type, subtype=a.subtype))
            akey[a.id] = a.id
        extra_codes = {}
        ents = session.execute(select(p2m.Entity)).scalars().all()
        for e in ents:
            session.add(t.DimEntity(entity_key=e.id, code=e.code, name=e.name_en, currency=e.functional_ccy))
        for c in session.execute(select(m.Customer)).scalars():
            session.add(t.DimParty(party_key=c.id, kind="CUSTOMER", code=c.code, name=c.name_en))
        for s_ in session.execute(select(m.Supplier)).scalars():
            session.add(t.DimParty(party_key=100000 + s_.id, kind="SUPPLIER", code=s_.code, name=s_.name_en))
        session.flush()
        rows = session.execute(select(m.JournalLine, m.JournalEntry).join(m.JournalEntry, m.JournalEntry.id == m.JournalLine.entry_id)
                               .where(m.JournalEntry.status == "POSTED").order_by(m.JournalEntry.date, m.JournalLine.id)).all()
        dates, n = {}, 0
        for jl, je in rows:
            dk = je.date.year * 10000 + je.date.month * 100 + je.date.day
            if dk not in dates:
                dates[dk] = t.DimDate(date_key=dk, date=je.date, year=je.date.year, quarter=(je.date.month - 1) // 3 + 1, month=je.date.month,
                                      month_name=je.date.strftime("%B"))
                session.add(dates[dk])
        session.flush()
        for jl, je in rows:
            dk = je.date.year * 10000 + je.date.month * 100 + je.date.day
            party = jl.customer_id or (100000 + jl.supplier_id if jl.supplier_id else None)
            session.add(t.FactGL(date_key=dk, account_key=akey[jl.account_id], party_key=party, entry_ref=je.ref, debit=jl.debit, credit=jl.credit))
            n += 1
        session.flush()
        yrs = years or sorted({d.year for d in dates.values()})
        for y in yrs:
            try:
                ext = kpi.extended(kpi.figures(session, y))
            except Exception:  # noqa: BLE001 - a year without data yields no KPI facts
                continue
            for k, v in ext.items():
                if v["value"] is not None:
                    session.add(t.FactKpi(year=y, kpi=k, value=float(v["value"]), scope="ALFA"))
        session.flush()
        checks = validate(session)
        create_views(session)
        run.status = "OK" if all(c["ok"] for c in checks) else "FAILED_CHECKS"
        run.rows_loaded, run.finished_at, run.checks_json = n, datetime.utcnow(), json.dumps(checks)
        session.flush()
        return dict(run_id=run.id, rows=n, status=run.status, checks=checks)
    except Exception as e:  # noqa: BLE001
        run.status, run.finished_at, run.checks_json = "ERROR", datetime.utcnow(), json.dumps([dict(name="etl", ok=False, detail=str(e))])
        session.flush()
        raise


def validate(session):
    """Warehouse vs ledger reconciliation. All checks must be ok."""
    src = session.execute(select(func.count(m.JournalLine.id)).join(m.JournalEntry, m.JournalEntry.id == m.JournalLine.entry_id)
                          .where(m.JournalEntry.status == "POSTED")).scalar()
    fact = session.execute(select(func.count(t.FactGL.id))).scalar()
    sd, sc = session.execute(select(func.sum(m.JournalLine.debit), func.sum(m.JournalLine.credit)).join(m.JournalEntry, m.JournalEntry.id == m.JournalLine.entry_id)
                             .where(m.JournalEntry.status == "POSTED")).one()
    fd, fc = session.execute(select(func.sum(t.FactGL.debit), func.sum(t.FactGL.credit))).one()
    orphan = session.execute(select(func.count(t.FactGL.id)).outerjoin(t.DimAccount, t.DimAccount.account_key == t.FactGL.account_key)
                             .where(t.DimAccount.account_key.is_(None))).scalar()
    return [dict(name="row count equals ledger", ok=src == fact, detail="%s vs %s" % (src, fact)),
            dict(name="total debit equals ledger", ok=D(sd or 0) == D(fd or 0), detail="%s vs %s" % (sd, fd)),
            dict(name="total credit equals ledger", ok=D(sc or 0) == D(fc or 0), detail="%s vs %s" % (sc, fc)),
            dict(name="warehouse debit equals credit", ok=D(fd or 0) == D(fc or 0), detail="%s vs %s" % (fd, fc)),
            dict(name="no orphan account keys", ok=orphan == 0, detail=str(orphan))]


def refresh_if_stale(session, max_age_minutes=60):
    last = session.execute(select(func.max(t.EtlRun.finished_at)).where(t.EtlRun.status == "OK")).scalar()
    if last and datetime.utcnow() - last < timedelta(minutes=max_age_minutes):
        return dict(refreshed=False, last=str(last))
    return dict(refreshed=True, **run_etl(session))


def export_dataset(session, view, fmt="csv"):
    """Exportable datasets: any v_pbi_* view as CSV bytes."""
    if view not in VIEWS:
        raise ValueError("unknown dataset")
    import csv, io
    res = session.execute(text("SELECT * FROM %s" % view))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(res.keys())
    for r in res:
        w.writerow(r)
    return buf.getvalue().encode("utf-8-sig")


if __name__ == "__main__":
    from ..db import SessionLocal
    from .migrate import apply as migrate_apply
    s = SessionLocal()
    migrate_apply(s)
    out = refresh_if_stale(s, int(sys.argv[1]) if len(sys.argv) > 1 else 0)
    s.commit()
    print(json.dumps(out, default=str)[:500])
