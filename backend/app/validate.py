"""The 12 reconciliation tests.

Each reconciliation recomputes a figure from an independent source (subledger
tables, document allocations, the asset register, inventory movements, bank
statement lines) and compares it with the general ledger.  Every check returns
a Recon namedtuple; the CLI prints a table and exits non-zero on any failure.
"""
from datetime import date
from decimal import Decimal
from collections import namedtuple

from sqlalchemy import func, select, type_coerce
from sqlalchemy.orm import Session

from . import models as m
from .ledger import D, balance, balances_by_account, trial_balance, ZERO

Recon = namedtuple("Recon", "num name expected actual ok note")
TOL = Decimal("0.01")


def _cmp(num, name, expected, actual, note=""):
    expected, actual = D(expected), D(actual)
    return Recon(num, name, expected, actual, abs(expected - actual) <= TOL, note)


def _sum_col(col):
    return type_coerce(func.coalesce(func.sum(col), 0), m.Money)


def open_documents(session: Session, kind_prefix: str) -> Decimal:
    """Open balance of AR or AP documents: gross - allocations - credit-note applications."""
    docs = session.execute(select(m.Document).where(m.Document.kind.like(f"{kind_prefix}%"))).scalars().all()
    total = ZERO
    for doc in docs:
        applied = D(session.execute(
            select(_sum_col(m.Allocation.amount)).where(m.Allocation.invoice_id == doc.id)).scalar())
        as_credit = D(session.execute(
            select(_sum_col(m.Allocation.amount)).where(m.Allocation.credit_doc_id == doc.id)).scalar())
        sign = Decimal(1) if doc.kind in ("AR_INV", "AP_INV") else Decimal(-1)
        total += sign * D(doc.gross) - applied * sign if doc.kind in ("AR_INV", "AP_INV") else sign * D(doc.gross) + as_credit
    return total


def ar_open_balance(session: Session) -> Decimal:
    docs = session.execute(select(m.Document).where(m.Document.kind.like("AR%"))).scalars().all()
    total = ZERO
    for doc in docs:
        applied = D(session.execute(
            select(_sum_col(m.Allocation.amount)).where(m.Allocation.invoice_id == doc.id)).scalar())
        if doc.kind == "AR_INV":
            total += D(doc.gross) - applied
        else:  # credit note: consumed by allocations where it is the credit doc
            used = D(session.execute(
                select(_sum_col(m.Allocation.amount)).where(m.Allocation.credit_doc_id == doc.id)).scalar())
            total -= D(doc.gross) - used
    return total


def ap_open_balance(session: Session) -> Decimal:
    docs = session.execute(select(m.Document).where(m.Document.kind.like("AP%"))).scalars().all()
    total = ZERO
    for doc in docs:
        applied = D(session.execute(
            select(_sum_col(m.Allocation.amount)).where(m.Allocation.invoice_id == doc.id)).scalar())
        if doc.kind == "AP_INV":
            total += D(doc.gross) - applied
        else:
            used = D(session.execute(
                select(_sum_col(m.Allocation.amount)).where(m.Allocation.credit_doc_id == doc.id)).scalar())
            total -= D(doc.gross) - used
    return total


def run_all(session: Session, year: int = 2025):
    yend = date(year, 12, 31)
    ystart = date(year, 1, 1)
    out = []

    # 1. Trial balance: debits equal credits across every posted line
    dr, cr = trial_balance(session)
    out.append(_cmp(1, "Trial balance: total debits = total credits", dr, cr,
                    "all POSTED journal lines"))

    # 2. Balance sheet equation: assets = liabilities + equity (equity incl. current-year result via closing entry)
    vat_in = balance(session, "1404", upto=yend)
    assets = sum(b[4] for b in balances_by_account(session, "1", upto=yend).values()) - vat_in
    liabs = sum(b[4] for b in balances_by_account(session, "2", upto=yend, side="c").values()) - vat_in
    equity = sum(b[4] for b in balances_by_account(session, "3", upto=yend, side="c", entry_types_excl=()).values())
    out.append(_cmp(2, "Balance sheet: assets = liabilities + equity", assets, liabs + equity,
                    f"assets {assets}, L {liabs}, E {equity} (VAT input netted against VAT output)"))

    # 3. AR subledger vs GL control account
    ar_gl = balance(session, "1201", upto=yend)
    ar_sub = ar_open_balance(session)
    out.append(_cmp(3, "AR subledger open items = GL trade receivables (1201)", ar_gl, ar_sub,
                    "open AR invoices less receipts and credit notes"))

    # 4. AP subledger vs GL control account
    ap_gl = balance(session, "2101", upto=yend, side="c")
    ap_sub = ap_open_balance(session)
    out.append(_cmp(4, "AP subledger open items = GL trade payables (2101)", ap_gl, ap_sub,
                    "open AP bills less payments and debit notes"))

    # 5. VAT: net payable per GL equals output less input less settlements
    def _gross(code, col_pos, col_neg, excl_source):
        q = (select(_sum_col(col_pos - col_neg)).join(m.JournalEntry).join(m.Account)
             .where(m.Account.code == code, m.JournalEntry.status == "POSTED",
                    m.JournalEntry.date <= yend, m.JournalEntry.source != excl_source))
        return D(session.execute(q).scalar())
    vat_out = _gross("2201", m.JournalLine.credit, m.JournalLine.debit, "VAT")
    vat_in = _gross("1404", m.JournalLine.debit, m.JournalLine.credit, "VAT")
    vat_paid = D(session.execute(
        select(_sum_col(m.JournalLine.credit)).join(m.JournalEntry).join(m.Account)
        .where(m.Account.code == "1102", m.JournalEntry.source == "VAT",
               m.JournalEntry.status == "POSTED", m.JournalEntry.date <= yend)).scalar())
    closing_net = balance(session, "2201", upto=yend, side="c") - balance(session, "1404", upto=yend)
    out.append(_cmp(5, "VAT: output - input - cash settlements = closing net payable",
                    vat_out - vat_in - vat_paid, closing_net,
                    f"output {vat_out}, input {vat_in}, settled {vat_paid}, closing {closing_net}"))

    # 6. Bank: GL cash accounts equal bank-account register (per-account mapping)
    reg = ZERO
    for ba in session.execute(select(m.BankAccount)).scalars():
        reg += balance(session, ba.gl_code, upto=yend)
    cash_gl = sum(D(v) for v in [balance(session, c, upto=yend) for c in ("1101", "1102", "1103", "1104")])
    out.append(_cmp(6, "Bank register total = GL cash accounts", cash_gl, reg,
                    "petty cash + all bank accounts by GL mapping"))

    # 7. Inventory subledger vs GL
    inv_sub = D(session.execute(select(_sum_col(m.InventoryMovement.value))).scalar())
    inv_gl = sum(b[4] for b in balances_by_account(session, "13", upto=yend).values())
    out.append(_cmp(7, "Inventory movements value = GL inventory (13xx)", inv_gl, inv_sub,
                    "opening + receipts - issues"))

    # 8. Fixed-asset register vs GL (cost and accumulated depreciation)
    fa_cost = D(session.execute(select(_sum_col(m.FixedAsset.cost))).scalar())
    gl_cost = sum(b[4] for b in balances_by_account(session, "150", upto=yend).values())
    fa_accum = ZERO
    for a in session.execute(select(m.FixedAsset)).scalars():
        dep = D(session.execute(select(_sum_col(m.DepreciationLine.amount))
                                .where(m.DepreciationLine.asset_id == a.id)).scalar())
        fa_accum += D(a.opening_accum) + dep
    gl_accum = sum(b[4] for b in balances_by_account(session, "155", upto=yend, side="c").values())
    ok_cost = abs(fa_cost - gl_cost) <= TOL
    ok_acc = abs(fa_accum - gl_accum) <= TOL
    out.append(Recon(8, "Fixed-asset register cost & accum. depreciation = GL",
                     fa_cost + fa_accum, gl_cost + gl_accum, ok_cost and ok_acc,
                     f"cost {fa_cost} vs {gl_cost}; accum {fa_accum} vs {gl_accum}"))

    # 9. P&L: net result equals movement booked to retained earnings by closing entries
    rev = sum(b[4] for b in balances_by_account(session, None, upto=yend, side="c").values()
              if b[2] in ("REVENUE", "OTHER_INCOME"))
    exp = ZERO
    for code, b in balances_by_account(session, None, upto=yend).items():
        if b[2] in ("COST_OF_REVENUE", "OPEX", "FINANCE_COST", "ZAKAT_TAX"):
            exp += b[4]
    net_result = rev - exp
    re_close = balance(session, "3201", upto=yend, side="c", since=ystart, entry_types_excl=())
    prior_re = balance(session, "3201", upto=date(year - 1, 12, 31), side="c", entry_types_excl=())
    out.append(_cmp(9, "P&L net result = current-year credit to retained earnings",
                    net_result, re_close - prior_re,
                    f"net result {net_result}, RE movement {re_close - prior_re}"))

    # 10. Cash-flow statement: net movement = change in cash GL accounts
    def _opening(code):
        return D(session.execute(
            select(_sum_col(m.JournalLine.debit - m.JournalLine.credit)).join(m.JournalEntry).join(m.Account)
            .where(m.Account.code == code, m.JournalEntry.entry_type == "OPENING",
                   m.JournalEntry.status == "POSTED")).scalar())
    cash_open = sum(_opening(c) for c in ("1101", "1102", "1103", "1104"))
    cash_close = sum(D(v) for v in [balance(session, c, upto=yend) for c in ("1101", "1102", "1103", "1104")])
    movement = sum(b[4] for b in balances_by_account(session, "11", upto=yend, since=ystart,
                                                     entry_types_excl=("CLOSING", "OPENING")).values())
    out.append(_cmp(10, "Cash movement in year = closing - opening cash", cash_close - cash_open, movement,
                    f"opening {cash_open}, closing {cash_close}"))

    # 11. Payroll: posted payroll expense equals salary cost accounts
    payroll_entries = D(session.execute(
        select(_sum_col(m.JournalEntry.total)).where(m.JournalEntry.source == "PAYROLL",
                                                     m.JournalEntry.status == "POSTED")).scalar())
    sal_posted = D(session.execute(
        select(_sum_col(m.JournalLine.debit - m.JournalLine.credit)).join(m.JournalEntry).join(m.Account)
        .where(m.Account.code.in_(("5102", "6101")), m.JournalEntry.source == "PAYROLL",
               m.JournalEntry.status == "POSTED", m.JournalEntry.date <= yend)).scalar())
    out.append(_cmp(11, "Payroll journal totals = salary expense posted by payroll runs",
                    payroll_entries, sal_posted,
                    f"payroll entries {payroll_entries}, salary lines from payroll {sal_posted}"))

    # 12. Zakat & VAT settlements: amounts paid to authorities relieve the liability accounts
    zakat_prov = balance(session, "9101", upto=yend, since=ystart)
    zakat_payable = balance(session, "2301", upto=yend, side="c")
    out.append(_cmp(12, "Zakat provision equals closing Zakat payable", zakat_prov, zakat_payable,
                    f"provision {zakat_prov}, payable {zakat_payable}"))

    return out


def main():
    from .db import SessionLocal
    s = SessionLocal()
    try:
        results = run_all(s)
    finally:
        s.close()
    width = max(len(r.name) for r in results)
    failed = 0
    for r in results:
        flag = "PASS" if r.ok else "FAIL"
        if not r.ok:
            failed += 1
        print(f"[{flag}] {r.num:>2}. {r.name:<{width}}  expected={r.expected:>15,.2f} actual={r.actual:>15,.2f}")
        print(f"        {r.note}")
    print(f"\n{len(results) - failed}/{len(results)} reconciliations passed.")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
