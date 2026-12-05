"""Shared ledger query helpers used by validation, reports, KPIs and the API.

All amounts are Decimal SAR (the Money column type converts stored integer
halalas to Decimal).  Every figure is computed from POSTED journal lines only;
nothing is hard-coded.
"""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy import type_coerce

from . import models as m

ZERO = Decimal("0")


def _sum_col(side: str):
    col = m.JournalLine.debit - m.JournalLine.credit
    if side == "c":
        col = -col
    return type_coerce(func.coalesce(func.sum(col), 0), m.Money)


def balance(session: Session, code_prefix, upto: date = None, side: str = "d",
            entry_types_excl=("CLOSING",), since: date = None) -> Decimal:
    """Signed balance of one account code or prefix ('41' matches 41xx).

    side='d' returns debits-minus-credits, side='c' the opposite.
    entry_types_excl filters journal entry types (CLOSING excluded by default
    so P&L prefixes give the year's result; pass () to include everything).
    """
    q = (select(_sum_col(side)).join(m.JournalEntry).join(m.Account)
         .where(m.JournalEntry.status == "POSTED"))
    if len(str(code_prefix)) == 4:
        q = q.where(m.Account.code == str(code_prefix))
    else:
        q = q.where(m.Account.code.like(f"{code_prefix}%"))
    if upto:
        q = q.where(m.JournalEntry.date <= upto)
    if since:
        q = q.where(m.JournalEntry.date >= since)
    if entry_types_excl:
        q = q.where(~m.JournalEntry.entry_type.in_(tuple(entry_types_excl)))
    return D(session.execute(q).scalar())


def D(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x or 0))


def balances_by_account(session: Session, prefix=None, upto: date = None,
                        side: str = "d", entry_types_excl=("CLOSING",),
                        since: date = None):
    """{code: (name_en, name_ar, type, subtype, signed_balance)} for accounts with non-zero balance."""
    col = m.JournalLine.debit - m.JournalLine.credit
    if side == "c":
        col = -col
    q = (select(m.Account.code, m.Account.name_en, m.Account.name_ar, m.Account.type, m.Account.subtype,
                type_coerce(func.coalesce(func.sum(col), 0), m.Money))
         .join(m.JournalLine, m.JournalLine.account_id == m.Account.id)
         .join(m.JournalEntry, m.JournalEntry.id == m.JournalLine.entry_id)
         .where(m.JournalEntry.status == "POSTED")
         .group_by(m.Account.id).order_by(m.Account.code))
    if prefix:
        q = q.where(m.Account.code.like(f"{prefix}%"))
    if upto:
        q = q.where(m.JournalEntry.date <= upto)
    if since:
        q = q.where(m.JournalEntry.date >= since)
    if entry_types_excl:
        q = q.where(~m.JournalEntry.entry_type.in_(tuple(entry_types_excl)))
    out = {}
    for code, en, ar, typ, sub, bal in session.execute(q):
        if D(bal) != ZERO:
            out[code] = (en, ar, typ, sub, D(bal))
    return out


def monthly_series(session: Session, code_prefix, year: int, side: str = "d",
                   entry_types_excl=("CLOSING",)):
    """List of 12 Decimals: net movement per calendar month for the prefix."""
    col = m.JournalLine.debit - m.JournalLine.credit
    if side == "c":
        col = -col
    q = (select(func.extract("month", m.JournalEntry.date),
                type_coerce(func.coalesce(func.sum(col), 0), m.Money))
         .join(m.JournalEntry).join(m.Account)
         .where(m.JournalEntry.status == "POSTED",
                m.Account.code.like(f"{code_prefix}%"),
                func.extract("year", m.JournalEntry.date) == year)
         .group_by(func.extract("month", m.JournalEntry.date)))
    if entry_types_excl:
        q = q.where(~m.JournalEntry.entry_type.in_(tuple(entry_types_excl)))
    out = [ZERO] * 12
    for month, val in session.execute(q):
        out[int(month) - 1] = D(val)
    return out


def trial_balance(session: Session, upto: date = None):
    """(total_debits, total_credits) over POSTED lines."""
    q = select(type_coerce(func.coalesce(func.sum(m.JournalLine.debit), 0), m.Money),
               type_coerce(func.coalesce(func.sum(m.JournalLine.credit), 0), m.Money)
               ).join(m.JournalEntry).where(m.JournalEntry.status == "POSTED")
    if upto:
        q = q.where(m.JournalEntry.date <= upto)
    dr, cr = session.execute(q).one()
    return D(dr), D(cr)


def pl_account(session, prefix, year, upto: date = None):
    """Year-to-date P&L balance for a prefix, revenue-style sign (credit positive)."""
    return balance(session, prefix, upto=upto or date(year, 12, 31), side="c",
                   since=date(year, 1, 1))
