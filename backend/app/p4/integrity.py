"""Accounting integrity checks computed directly from posted journal lines (v2.2.0).
Each check returns pass/fail with the numbers, so a failing check is visible, not hidden."""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select, type_coerce

from .. import models as m
from ..ledger import balances_by_account, trial_balance

D = Decimal
Z = D("0.00")
PL = ("REVENUE", "DIRECT_COST", "OPEX", "OTHER_INCOME", "FINANCE_COST", "TAX", "ZAKAT", "OTHER_EXPENSE", "DEPRECIATION")


def type_totals(session, year, upto=None):
    upto = upto or date(year, 12, 31)
    bs = balances_by_account(session, upto=upto)                 # cumulative, closing entries excluded
    pl = balances_by_account(session, upto=upto, since=date(year, 1, 1))
    return bs, pl


def statements(session, year):
    """Assets / liabilities / equity from the ledger by account type; P&L for the year. Sign: Dr-Cr."""
    bs, pl = type_totals(session, year)
    types = sorted({v[2] for v in bs.values()} | {v[2] for v in pl.values()})
    assets = sum((v[4] for k, v in bs.items() if v[2] == "ASSET"), Z)
    liab = -sum((v[4] for k, v in bs.items() if v[2] == "LIABILITY"), Z)
    equity_acc = -sum((v[4] for k, v in bs.items() if v[2] == "EQUITY"), Z)
    pl_types = [t for t in types if t not in ("ASSET", "LIABILITY", "EQUITY")]
    # prior-year P&L is in retained earnings only if closed; include prior-year result so the equation holds
    cum_result = -sum((v[4] for k, v in bs.items() if v[2] in pl_types), Z)
    year_result = -sum((v[4] for k, v in pl.items() if v[2] in pl_types), Z)
    return dict(year=year, assets=assets, liabilities=liab, equity_accounts=equity_acc,
                cumulative_result=cum_result, year_result=year_result,
                equity_total=equity_acc + cum_result, pl_types=pl_types)


def run(session, year=2025):
    s = statements(session, year)
    dr, cr = trial_balance(session)
    checks = []

    def chk(name, ok, **detail):
        checks.append(dict(check=name, ok=bool(ok), **detail))

    chk("debits equal credits (all posted lines)", dr == cr, debits=dr, credits=cr)
    unbalanced = session.execute(
        select(m.JournalEntry.ref).join(m.JournalLine, m.JournalLine.entry_id == m.JournalEntry.id)
        .where(m.JournalEntry.status == "POSTED").group_by(m.JournalEntry.id, m.JournalEntry.ref)
        .having(func.sum(m.JournalLine.debit) != func.sum(m.JournalLine.credit))).all()
    chk("every posted entry balances", not unbalanced, unbalanced=[r[0] for r in unbalanced][:10])
    diff = s["assets"] - s["liabilities"] - s["equity_total"]
    chk("assets = liabilities + equity (ledger by account type)", diff == Z, assets=s["assets"],
        liabilities=s["liabilities"], equity=s["equity_total"], difference=diff)
    bs, pl = type_totals(session, year)
    tb_sum = sum((v[4] for v in bs.values()), Z)
    chk("trial balance sums to zero", tb_sum == Z, sum=tb_sum)
    from ..p3 import kpi
    f = kpi.figures(session, year)
    vat_in = bs.get("1404", (0, 0, 0, 0, Z))[4]
    gap = D(str(f["total_assets"])) + vat_in - s["assets"]
    chk("KPI total assets (+ VAT input netted against VAT output) reconcile to ledger assets", abs(gap) < D("0.01"),
        kpi=f["total_assets"], vat_input_netted=vat_in, ledger=s["assets"], difference=gap)
    chk("KPI net profit reconciles to ledger P&L", abs(D(str(f["net_profit"])) - s["year_result"]) < D("0.01"),
        kpi=f["net_profit"], ledger=s["year_result"])
    cash_codes = [c for c, v in bs.items() if v[3] == "cash"]
    cash_total = sum((bs[c][4] for c in cash_codes), Z)

    return dict(year=year, checks=checks, passed=all(c["ok"] for c in checks), statements=s)
