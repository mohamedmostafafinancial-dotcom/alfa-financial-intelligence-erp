"""Budget scenarios and the 13-week treasury forecast.

Scenarios re-run the FY2026 P&L under different growth/cost assumptions stored
in the scenarios table.  The 13-week forecast projects weekly cash from the
open AR/AP subledger due dates plus recurring payroll, loan installments and
the quarterly VAT settlement.  Warnings flag weeks that breach the company's
minimum-cash policy.
"""
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .kpis import _pl
from .ledger import D, balance, ZERO
from .validate import ar_open_balance, ap_open_balance

MIN_CASH_POLICY = Decimal("300000")  # demo treasury policy: keep at least 300k SAR


def _open_docs(session, kind_prefix):
    docs = session.execute(select(m.Document).where(m.Document.kind.like(f"{kind_prefix}%"))).scalars().all()
    out = []
    for doc in docs:
        applied = D(session.execute(
            select(func_coalesce(m.Allocation.amount)).where(m.Allocation.invoice_id == doc.id)).scalar())
        if doc.kind.endswith("INV"):
            open_amt = D(doc.gross) - applied
        else:
            used = D(session.execute(
                select(func_coalesce(m.Allocation.amount)).where(m.Allocation.credit_doc_id == doc.id)).scalar())
            open_amt = -(D(doc.gross) - used)
        if open_amt != ZERO:
            out.append((doc, open_amt))
    return out


def func_coalesce(col):
    from sqlalchemy import func, type_coerce
    return type_coerce(func.coalesce(func.sum(col), 0), m.Money)


def scenario_pl(session: Session, year: int = 2025):
    """FY2026 P&L under each stored scenario. Returns list of dicts."""
    rev = _pl(session, "41", year)
    opex = _pl(session, "61", year)  # credit-positive -> negative balance
    results = []
    for sc in session.execute(select(m.ScenarioAssumption)).scalars():
        r = rev * D(str(1 + sc.revenue_growth))
        dc = -(r * D(str(sc.direct_cost_ratio)))
        ox = opex * D(str(1 + sc.opex_growth))
        dep = -D(sc.depreciation)
        fin = -D(sc.finance_costs)
        gross = r + dc
        ebitda = gross + ox
        ebit = ebitda + dep
        pbz = ebit + fin
        zak = -(pbz * D(str(sc.zakat_rate_on_profit))) if pbz > 0 else ZERO
        q = lambda v: D(v).quantize(Decimal("0.01"))
        results.append(dict(key=sc.key, name_en=sc.name_en, name_ar=sc.name_ar,
                            revenue=q(r), direct_costs=q(dc), gross_profit=q(gross), opex=q(ox),
                            ebitda=q(ebitda), depreciation=q(dep), ebit=q(ebit),
                            finance_costs=q(fin), profit_before_zakat=q(pbz), zakat=q(zak),
                            net_profit=q(pbz + zak),
                            assumptions=dict(revenue_growth=sc.revenue_growth,
                                             direct_cost_ratio=sc.direct_cost_ratio,
                                             opex_growth=sc.opex_growth)))
    return results


def thirteen_week_forecast(session: Session, start: date = None, year: int = 2025):
    """Weekly cash projection for 13 weeks from `start` (default: first Monday after year-end)."""
    if start is None:
        start = date(year, 12, 31)
        while start.weekday() != 0:
            start += timedelta(days=1)
    cash = sum(balance(session, c, upto=date(year, 12, 31)) for c in ("1101", "1102", "1103", "1104"))

    # weekly bucket helper
    def week_idx(d):
        delta = (d - start).days
        return delta // 7 if 0 <= delta < 91 else None

    inflow = [ZERO] * 13
    outflow = [ZERO] * 13
    for doc, amt in _open_docs(session, "AR"):
        wi = week_idx(doc.due_date or doc.date)
        if wi is not None:
            inflow[wi] += amt
    for doc, amt in _open_docs(session, "AP"):
        wi = week_idx(doc.due_date or doc.date)
        if wi is not None:
            outflow[wi] += -amt if amt < 0 else amt

    # recurring commitments: monthly payroll (2.77M/12), loan installments, quarterly VAT
    payroll_monthly = ((balance(session, "5102", upto=date(year, 12, 31), since=date(year, 1, 1))
                        + balance(session, "6101", upto=date(year, 12, 31), since=date(year, 1, 1))) / 12
                       ).quantize(Decimal("0.01"))
    loan_monthly = ZERO
    for ln in session.execute(select(m.Loan)).scalars():
        if ln.installment:
            loan_monthly += D(ln.installment)
    vat_quarterly = balance(session, "2201", upto=date(year, 12, 31), side="c") \
        - balance(session, "1404", upto=date(year, 12, 31))
    for w in range(13):
        week_end = start + timedelta(days=w * 7 + 6)
        if week_end.day >= 25:  # payroll week (27th) and loan installments
            outflow[w] += payroll_monthly + loan_monthly
        if week_end.month in (3, 6, 9, 12) and week_end.day >= 25:
            outflow[w] += vat_quarterly

    weeks, warnings = [], []
    bal = cash
    min_bal, min_week = cash, 0
    for w in range(13):
        open_b = bal
        bal = bal + inflow[w] - outflow[w]
        ws, we = start + timedelta(days=w * 7), start + timedelta(days=w * 7 + 6)
        weeks.append(dict(week=w + 1, start=ws.isoformat(), end=we.isoformat(),
                          opening=open_b, receipts=inflow[w], payments=outflow[w], closing=bal))
        if bal < min_bal:
            min_bal, min_week = bal, w + 1
        if bal < ZERO:
            warnings.append(dict(week=w + 1, level="critical",
                                 message_en=f"Negative projected cash {bal:,.0f} SAR in week {w+1} ({ws} - {we}).",
                                 message_ar=f"نقدية متوقعة سالبة {bal:,.0f} ريال في الأسبوع {w+1}."))
        elif bal < MIN_CASH_POLICY:
            warnings.append(dict(week=w + 1, level="warning",
                                 message_en=f"Projected cash {bal:,.0f} SAR falls below the {MIN_CASH_POLICY:,.0f} SAR policy floor in week {w+1}.",
                                 message_ar=f"النقدية المتوقعة {bal:,.0f} ريال تقل عن الحد الأدنى للسيولة {MIN_CASH_POLICY:,.0f} ريال في الأسبوع {w+1}."))
    return dict(start=start.isoformat(), opening_cash=cash, min_cash_policy=MIN_CASH_POLICY,
                weeks=weeks, min_balance=min_bal, min_balance_week=min_week,
                ending_cash=bal, warnings=warnings,
                notes="Receipts/payments bucketed by document due dates; payroll, loan installments and the "
                      "quarterly VAT settlement added as recurring commitments. Demonstration model.")
