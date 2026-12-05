"""Module D: financial control: bank reconciliation, AR, AP, inventory, working capital."""
import hashlib
import io
import re
from collections import defaultdict, deque
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select

from .. import models as m
from ..accounting import audit as audit_log
from ..services import open_balances
from . import models as t

D = Decimal
ZERO = D("0.00")


def q2(x):
    return D(str(x)).quantize(D("0.01"), rounding=ROUND_HALF_UP)


class ControlError(Exception):
    pass


# ---- bank reconciliation ----------------------------------------------------------------------------
def parse_statement(content: bytes, filename: str):
    """CSV or Excel (.xlsx) -> [{date, description, amount, reference}]. Accepts either an `amount`
    column or `debit`/`credit` columns (debit = money out)."""
    import pandas as pd
    name = filename.lower()
    if name.endswith((".xlsx", ".xls")):
        df = pd.read_excel(io.BytesIO(content), dtype=str)
    elif name.endswith(".csv"):
        df = pd.read_csv(io.BytesIO(content), dtype=str)
    else:
        raise ControlError("unsupported statement format: use .csv or .xlsx")
    df.columns = [str(c).strip().lower() for c in df.columns]
    if "date" not in df.columns:
        raise ControlError("statement needs a date column")
    rows = []
    for i, r in df.fillna("").iterrows():
        try:
            d = pd.to_datetime(r["date"]).date()
            if "amount" in df.columns and str(r["amount"]).strip() != "":
                amt = D(str(r["amount"]).replace(",", ""))
            else:
                cr = D(str(r.get("credit", "") or "0").replace(",", ""))
                db = D(str(r.get("debit", "") or "0").replace(",", ""))
                amt = cr - db
        except Exception as e:  # noqa: BLE001
            raise ControlError("row %d is invalid: %s" % (i + 2, e))
        rows.append(dict(date=d, description=str(r.get("description", ""))[:200], amount=q2(amt),
                         reference=str(r.get("reference", ""))[:40]))
    if not rows:
        raise ControlError("statement has no rows")
    return rows


def _line_key(bank_id, r):
    return (bank_id, r["date"], q2(r["amount"]), (r["reference"] or r["description"]).strip().lower())


def import_statement(session, bank_account_id, content: bytes, filename, user, tenant="default"):
    sha = hashlib.sha256(content).hexdigest()
    prior = session.execute(select(t.BankImportBatch).where(t.BankImportBatch.bank_account_id == bank_account_id,
                                                            t.BankImportBatch.sha256 == sha,
                                                            t.BankImportBatch.tenant_id == tenant)).scalars().first()
    if prior:
        raise ControlError("this exact file was already imported (batch %d)" % prior.id)
    rows = parse_statement(content, filename)
    existing = {_line_key(bank_account_id, dict(date=l.date, amount=l.amount, reference=l.reference or "",
                                                description=l.description or ""))
                for l in session.execute(select(m.BankStatementLine).where(m.BankStatementLine.bank_account_id == bank_account_id)).scalars()}
    new = dup = 0
    for r in rows:
        k = _line_key(bank_account_id, r)
        if k in existing:
            dup += 1
            continue
        existing.add(k)
        session.add(m.BankStatementLine(bank_account_id=bank_account_id, date=r["date"], description=r["description"],
                                        amount=r["amount"], reference=r["reference"], matched=False))
        new += 1
    b = t.BankImportBatch(bank_account_id=bank_account_id, filename=filename, sha256=sha, lines_new=new,
                          lines_duplicate=dup, imported_by=user, tenant_id=tenant)
    session.add(b)
    session.flush()
    audit_log(session, user, "BANK_IMPORT", "p3_bank_batch", b.id, dict(new=new, duplicates=dup))
    return b


def _gl_lines(session, bank_account_id, upto: date = None):
    ba = session.get(m.BankAccount, bank_account_id)
    acc = session.execute(select(m.Account).where(m.Account.code == ba.gl_code)).scalars().one()
    q = (select(m.JournalLine, m.JournalEntry).join(m.JournalEntry, m.JournalEntry.id == m.JournalLine.entry_id)
         .where(m.JournalLine.account_id == acc.id, m.JournalEntry.status == "POSTED"))
    if upto:
        q = q.where(m.JournalEntry.date <= upto)
    return [(jl, je) for jl, je in session.execute(q).all()]


def auto_match(session, bank_account_id, window_days=3, tenant="default"):
    matched_gl = {x for x in session.execute(select(t.BankMatch.journal_line_id)).scalars()}
    gl = [(jl, je) for jl, je in _gl_lines(session, bank_account_id) if jl.id not in matched_gl]
    lines = session.execute(select(m.BankStatementLine).where(m.BankStatementLine.bank_account_id == bank_account_id,
                                                              m.BankStatementLine.matched.is_(False))
                            .order_by(m.BankStatementLine.date, m.BankStatementLine.id)).scalars().all()
    used, made = set(), 0
    for kind in ("REFERENCE", "EXACT", "FUZZY"):
        for sl in lines:
            if sl.matched:
                continue
            best = None
            for jl, je in gl:
                if jl.id in used or D(jl.debit) - D(jl.credit) != D(sl.amount):
                    continue
                gap = abs((je.date - sl.date).days)
                text = ((sl.reference or "") + " " + (sl.description or "")).lower()
                ref_hit = bool(re.search(re.escape(je.ref.lower()), text)) or (je.source_ref and je.source_ref.lower() in text)
                ok = {"REFERENCE": ref_hit and gap <= 30, "EXACT": gap == 0, "FUZZY": gap <= window_days}[kind]
                if ok and (best is None or gap < best[0]):
                    best = (gap, jl)
            if best:
                jl = best[1]
                used.add(jl.id)
                sl.matched, sl.journal_line_id = True, jl.id
                session.add(t.BankMatch(statement_line_id=sl.id, journal_line_id=jl.id, kind=kind,
                                        score=1.0 if kind != "FUZZY" else 0.7, tenant_id=tenant))
                made += 1
    session.flush()
    return made


def manual_match(session, statement_line_id, journal_line_id, user, tenant="default"):
    sl = session.get(m.BankStatementLine, statement_line_id)
    jl = session.get(m.JournalLine, journal_line_id)
    if sl.matched:
        raise ControlError("statement line already matched")
    if D(jl.debit) - D(jl.credit) != D(sl.amount):
        raise ControlError("amounts differ; manual match requires equal amounts (post an adjusting entry first)")
    sl.matched, sl.journal_line_id = True, jl.id
    session.add(t.BankMatch(statement_line_id=sl.id, journal_line_id=jl.id, kind="MANUAL", score=1.0, tenant_id=tenant))
    audit_log(session, user, "BANK_MANUAL_MATCH", "bank_statement_line", sl.id)


def unmatched_report(session, bank_account_id, as_of: date):
    sl = [dict(id=l.id, date=l.date, description=l.description, amount=D(l.amount)) for l in
          session.execute(select(m.BankStatementLine).where(m.BankStatementLine.bank_account_id == bank_account_id,
                                                            m.BankStatementLine.matched.is_(False),
                                                            m.BankStatementLine.date <= as_of)).scalars()]
    matched_gl = {x for x in session.execute(select(t.BankMatch.journal_line_id)).scalars()}
    gl = [dict(line_id=jl.id, entry=je.ref, date=je.date, description=je.description, amount=D(jl.debit) - D(jl.credit))
          for jl, je in _gl_lines(session, bank_account_id, as_of) if jl.id not in matched_gl]
    return dict(statement_unmatched=sl, gl_unmatched=gl)


def reconciliation(session, bank_account_id, as_of: date, statement_closing_balance):
    """GL balance = statement balance - (unmatched statement) + (unmatched GL) must hold exactly.
    `unexplained` is what remains and must be zero before approval."""
    ba = session.get(m.BankAccount, bank_account_id)
    gl_bal = sum((D(jl.debit) - D(jl.credit) for jl, _ in _gl_lines(session, bank_account_id, as_of)), ZERO)
    un = unmatched_report(session, bank_account_id, as_of)
    s_un = sum((x["amount"] for x in un["statement_unmatched"]), ZERO)
    g_un = sum((x["amount"] for x in un["gl_unmatched"]), ZERO)
    expected_gl = D(str(statement_closing_balance)) - s_un + g_un
    return dict(bank=ba.name, gl_balance=gl_bal, statement_balance=q2(statement_closing_balance),
                unmatched_statement_total=s_un, unmatched_gl_total=g_un, unexplained=q2(gl_bal - expected_gl),
                reconciled=q2(gl_bal - expected_gl) == 0, **un)


def approve_reconciliation(session, batch_id, user, as_of: date, statement_closing_balance):
    b = session.get(t.BankImportBatch, batch_id)
    if user == b.imported_by:
        raise ControlError("maker-checker: the approver must be different from the importer")
    r = reconciliation(session, b.bank_account_id, as_of, statement_closing_balance)
    if not r["reconciled"]:
        raise ControlError("unexplained difference of %s: cannot approve" % r["unexplained"])
    b.status, b.approved_by = "APPROVED", user
    audit_log(session, user, "BANK_RECON_APPROVED", "p3_bank_batch", b.id)
    return r


# ---- accounts receivable ----------------------------------------------------------------------------
BUCKETS = ["CURRENT", "1-30", "31-60", "61-90", "90+"]


def _bucket(days):
    return 0 if days <= 0 else 1 if days <= 30 else 2 if days <= 60 else 3 if days <= 90 else 4


def ar_aging(session, as_of: date):
    by = defaultdict(lambda: [ZERO] * 5)
    for d, bal in open_balances(session, "AR_INV", as_of):
        by[d.customer_id][_bucket((as_of - (d.due_date or d.date)).days)] += D(bal)
    names = {c.id: c for c in session.execute(select(m.Customer)).scalars()}
    rows = []
    for cid, b in sorted(by.items()):
        c = names[cid]
        total = sum(b, ZERO)
        limit = D(c.credit_limit or 0)
        rows.append(dict(customer=c.name_en, buckets=dict(zip(BUCKETS, b)), total=total, credit_limit=limit,
                         over_limit=bool(limit and total > limit), overdue=sum(b[1:], ZERO)))
    return rows


def overdue_alerts(session, as_of: date, min_days=30):
    out = []
    for d, bal in open_balances(session, "AR_INV", as_of):
        days = (as_of - (d.due_date or d.date)).days
        if days >= min_days:
            out.append(dict(invoice=d.number, customer=d.customer.name_en if d.customer else None, open=D(bal), days_overdue=days))
    return sorted(out, key=lambda r: -r["days_overdue"])


def collection_forecast(session, as_of: date, history_delay_days: dict = None, default_delay=0):
    """Expected collection date = due date + the customer's historical average payment delay
    (from allocations), or default_delay when there is no history. Returns weekly buckets."""
    delays = history_delay_days if history_delay_days is not None else customer_payment_delays(session, as_of)
    rows, weekly = [], defaultdict(lambda: ZERO)
    for d, bal in open_balances(session, "AR_INV", as_of):
        delay = delays.get(d.customer_id, default_delay)
        exp = max((d.due_date or d.date) + timedelta(days=int(round(delay))), as_of)
        rows.append(dict(invoice=d.number, open=D(bal), expected=exp, delay_used=delay))
        weekly[(exp - as_of).days // 7] += D(bal)
    return dict(rows=rows, weekly={"week+%d" % k: v for k, v in sorted(weekly.items())},
                total=sum((r["open"] for r in rows), ZERO))


def customer_payment_delays(session, as_of: date):
    """Average (allocation date - due date) per customer over fully allocated invoices, weighted by amount."""
    acc = defaultdict(lambda: [D("0"), D("0")])
    for a, d in session.execute(select(m.Allocation, m.Document).join(m.Document, m.Document.id == m.Allocation.invoice_id)
                                .where(m.Document.kind == "AR_INV", m.Allocation.payment_id.isnot(None),
                                       m.Allocation.date <= as_of)).all():
        delay = (a.date - (d.due_date or d.date)).days
        acc[d.customer_id][0] += D(a.amount) * delay
        acc[d.customer_id][1] += D(a.amount)
    return {k: float(v[0] / v[1]) for k, v in acc.items() if v[1] > 0}


def dso(ar_balance, credit_sales, days):
    if D(str(credit_sales)) <= 0:
        raise ControlError("credit sales must be positive")
    return q2(D(str(ar_balance)) / D(str(credit_sales)) * D(str(days)))


# ---- accounts payable --------------------------------------------------------------------------------
def ap_aging(session, as_of: date):
    by = defaultdict(lambda: [ZERO] * 5)
    for d, bal in open_balances(session, "AP_INV", as_of):
        by[d.supplier_id][_bucket((as_of - (d.due_date or d.date)).days)] += D(bal)
    names = {s.id: s for s in session.execute(select(m.Supplier)).scalars()}
    return [dict(supplier=names[k].name_en, buckets=dict(zip(BUCKETS, b)), total=sum(b, ZERO)) for k, b in sorted(by.items())]


def duplicate_invoices(session):
    """Same supplier + same gross + same invoice date, or same supplier + number ignoring case/punctuation."""
    docs = session.execute(select(m.Document).where(m.Document.kind == "AP_INV")).scalars().all()
    seen, dups = {}, []
    for d in docs:
        k1 = (d.supplier_id, D(d.gross), d.date)
        k2 = (d.supplier_id, re.sub(r"[^a-z0-9]", "", d.number.lower()))
        for k in (("amt",) + k1, ("num",) + k2):
            if k in seen and seen[k] != d.id:
                dups.append(dict(invoice=d.number, duplicate_of=seen[k], rule="same amount and date" if k[0] == "amt" else "same number"))
            else:
                seen[k] = d.id
    return dups


def payment_proposal(session, as_of: date, cash_available, priorities: dict = None, tenant="default", early_discount_days=0):
    """Pick open AP invoices to pay within available cash. Order: priority (1 = highest, per supplier
    category map), then oldest due date. Nothing is paid: proposals need approval (see security3)."""
    priorities = priorities or {}
    cash = D(str(cash_available))
    items = []
    sup = {s.id: s for s in session.execute(select(m.Supplier)).scalars()}
    for d, bal in open_balances(session, "AP_INV", as_of):
        due = d.due_date or d.date
        items.append((priorities.get(sup[d.supplier_id].category, 3), due, d, D(bal)))
    items.sort(key=lambda x: (x[0], x[1], x[2].number))
    plan, left = [], cash
    for pr, due, d, bal in items:
        if bal <= left:
            plan.append(dict(invoice=d.number, supplier=sup[d.supplier_id].name_en, due=due, amount=bal, priority=pr, days_overdue=(as_of - due).days))
            left -= bal
    return dict(plan=plan, total=sum((p["amount"] for p in plan), ZERO), cash_left=left,
                deferred=len(items) - len(plan))


def dpo(ap_balance, purchases, days):
    if D(str(purchases)) <= 0:
        raise ControlError("purchases must be positive")
    return q2(D(str(ap_balance)) / D(str(purchases)) * D(str(days)))


# ---- inventory ---------------------------------------------------------------------------------------------
def fifo_valuation(movements: list):
    """movements: chronological [{date, qty (+in / -out), value (+in cost / unused for out)}] -> FIFO layers
    remaining, closing value and cost of issues. Raises on issue beyond stock (no negative inventory)."""
    layers, cogs = deque(), D("0")
    for mv in movements:
        q = D(str(mv["qty"]))
        if q > 0:
            layers.append([mv["date"], q, D(str(mv["value"])) / q])
        else:
            need = -q
            while need > 0:
                if not layers:
                    raise ControlError("issue exceeds available stock")
                take = min(need, layers[0][1])
                cogs += take * layers[0][2]
                layers[0][1] -= take
                need -= take
                if layers[0][1] == 0:
                    layers.popleft()
    qty = sum((l[1] for l in layers), D("0"))
    val = sum((l[1] * l[2] for l in layers), D("0"))
    return dict(qty=qty, value=q2(val), cogs=q2(cogs), layers=[dict(date=l[0], qty=l[1], unit_cost=l[2].quantize(D("0.0001"))) for l in layers])


def weighted_average_valuation(movements: list):
    qty, val, cogs = D("0"), D("0"), D("0")
    for mv in movements:
        q = D(str(mv["qty"]))
        if q > 0:
            qty += q
            val += D(str(mv["value"]))
        else:
            if -q > qty:
                raise ControlError("issue exceeds available stock")
            avg = val / qty
            cogs += -q * avg
            qty += q
            val += q * avg
    return dict(qty=qty, value=q2(val), cogs=q2(cogs), avg_cost=(val / qty).quantize(D("0.0001")) if qty else D("0"))


def inventory_aging(layers: list, as_of: date, slow_days=180, obsolete_days=365):
    """layers: output of fifo_valuation()['layers'] -> aging buckets plus slow-moving / obsolete flags
    (thresholds are configurable policy parameters)."""
    rows = []
    for l in layers:
        age = (as_of - l["date"]).days
        status = "OBSOLETE" if age > obsolete_days else "SLOW" if age > slow_days else "ACTIVE"
        rows.append(dict(age_days=age, qty=l["qty"], value=q2(l["qty"] * l["unit_cost"]), status=status))
    return rows


def inventory_turnover(cogs, opening_inventory, closing_inventory, days=365):
    avg = (D(str(opening_inventory)) + D(str(closing_inventory))) / 2
    if avg <= 0:
        raise ControlError("average inventory must be positive")
    turns = D(str(cogs)) / avg
    return dict(turnover=q2(turns), days_inventory=q2(D(days) / turns) if turns else None)


def item_valuation_from_db(session, sku, method="FIFO"):
    item = session.execute(select(m.InventoryItem).where(m.InventoryItem.sku == sku)).scalars().one()
    mv = session.execute(select(m.InventoryMovement).where(m.InventoryMovement.item_id == item.id)
                         .order_by(m.InventoryMovement.date, m.InventoryMovement.id)).scalars().all()
    seq = [dict(date=x.date, qty=x.qty, value=D(x.value)) for x in mv]
    return fifo_valuation(seq) if method == "FIFO" else weighted_average_valuation(seq)


# ---- working capital -------------------------------------------------------------------------------------------
def working_capital(ar, inventory, ap, revenue, cogs, current_assets, current_liabilities, cash, days=365):
    d_so = D(str(ar)) / D(str(revenue)) * days
    d_io = D(str(inventory)) / D(str(cogs)) * days
    d_po = D(str(ap)) / D(str(cogs)) * days
    ccc = d_so + d_io - d_po
    nwc = D(str(current_assets)) - D(str(current_liabilities))
    return dict(dso=q2(d_so), dio=q2(d_io), dpo=q2(d_po), ccc=q2(ccc),
                operating_wc_requirement=q2(D(str(ar)) + D(str(inventory)) - D(str(ap))),
                net_working_capital=q2(nwc), current_ratio=q2(D(str(current_assets)) / D(str(current_liabilities))),
                quick_ratio=q2((D(str(current_assets)) - D(str(inventory))) / D(str(current_liabilities))),
                cash_ratio=q2(D(str(cash)) / D(str(current_liabilities))))
