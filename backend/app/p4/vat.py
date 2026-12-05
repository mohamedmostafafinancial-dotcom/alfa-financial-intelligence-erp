"""VAT subledger-to-GL reconciliation (v2.2.0). Replaces the v2.1.0 comparison of cumulative document VAT with the
closing GL balance (which ignores settlements and opening balances).

Identity checked per side: GL closing = GL opening + GL activity from source documents - settlements.
Activity from documents must equal subledger VAT (exact). The opening layer is reported separately: any
difference between VAT carried on opening documents and the VAT balance in the opening journal is shown as an
open reconciling item, never silently absorbed."""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from .. import models as m

D = Decimal
Z = D("0.00")


def _gl(session, code, upto):
    rows = session.execute(
        select(m.JournalEntry.source, func.sum(m.JournalLine.debit), func.sum(m.JournalLine.credit))
        .join(m.JournalEntry, m.JournalEntry.id == m.JournalLine.entry_id)
        .join(m.Account, m.Account.id == m.JournalLine.account_id)
        .where(m.Account.code == code, m.JournalEntry.status == "POSTED", m.JournalEntry.date <= upto)
        .group_by(m.JournalEntry.source)).all()
    return {r[0]: (D(r[1] or 0), D(r[2] or 0)) for r in rows}


def _docs(session, kinds, upto, opening):
    rows = session.execute(select(m.Document.kind, func.sum(m.Document.vat)).where(
        m.Document.kind.in_(kinds), m.Document.status == "POSTED", m.Document.date <= upto,
        m.Document.is_opening == opening).group_by(m.Document.kind)).all()
    return {r[0]: D(r[1] or 0) for r in rows}


def vat_reconciliation(session, upto: date = date(2025, 12, 31)):
    out = {}
    for side, code, kinds, sign in (("output", "2201", ("AR_INV", "AR_CN"), 1), ("input", "1404", ("AP_INV", "AP_DN"), -1)):
        gl = _gl(session, code, upto)
        # credit-normal for output, debit-normal for input
        def net(src):
            d, c = gl.get(src, (Z, Z))
            return (c - d) if side == "output" else (d - c)
        closing = sum(((c - d) if side == "output" else (d - c) for d, c in gl.values()), Z)
        opening_gl = net("OPENING")
        settle = net("VAT")                       # negative of payments to ZATCA
        act_src = ("AR_INVOICE", "AR_CREDIT") if side == "output" else ("AP_INVOICE", "AP_DEBIT")
        gl_activity = sum((net(s) for s in act_src), Z)
        sub = _docs(session, kinds, upto, False)
        sub_activity = (sub.get(kinds[0], Z) - sub.get(kinds[1], Z)) if True else Z
        sub_open = _docs(session, kinds, upto, True)
        open_docs = sub_open.get(kinds[0], Z) - sub_open.get(kinds[1], Z)
        other = closing - opening_gl - gl_activity - settle
        out[side] = dict(
            gl_account=code, gl_closing=closing, gl_opening_journal=opening_gl, gl_document_activity=gl_activity,
            gl_settlements=settle, gl_other_postings=other,
            subledger_activity=sub_activity, activity_difference=gl_activity - sub_activity,
            activity_reconciled=(gl_activity - sub_activity) == Z,
            opening_documents_vat=open_docs, opening_difference=open_docs - opening_gl,
            opening_status=("RECONCILED" if open_docs == opening_gl else "OPEN_ITEM"),
            note=("Opening documents carry VAT computed from gross at the standard rate; the opening journal carries a "
                  "separate VAT balance. The difference is an unresolved opening-data item that needs owner confirmation "
                  "(was VAT on prior-year invoices already declared?)." if open_docs != opening_gl else ""))
    out["net_vat_payable_gl"] = out["output"]["gl_closing"] - out["input"]["gl_closing"]
    out["activity_reconciled"] = out["output"]["activity_reconciled"] and out["input"]["activity_reconciled"]
    return out
