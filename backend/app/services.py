"""Business services that post subledger documents to the general ledger."""
import json
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .accounting import (AccountingError, audit, create_entry, next_number, q2, account_by_code)
from .models import (Allocation, BankAccount, CostCenter, Customer, DepreciationLine, Document, FixedAsset,
                     AssetCategory, InventoryItem, InventoryMovement, JournalEntry, JournalLine, Payment,
                     Project, RecurringEntry, Supplier)

D = Decimal
VAT_RATE = D("0.15")
AR_CTRL, AP_CTRL = "1201", "2101"
VAT_OUT, VAT_IN = "2201", "1404"
CASH_DEFAULT = "1102"


def vat_of(net, rate=VAT_RATE):
    return q2(D(str(net)) * D(str(rate)))


def _bank_gl(session, bank_account_id):
    if not bank_account_id:
        return CASH_DEFAULT
    return session.get(BankAccount, bank_account_id).gl_code


# ---------------------------------------------------------------------------------- AR documents
def post_ar_invoice(session: Session, *, customer_id: int, date: date, net, revenue_account: str,
                    project_id: Optional[int] = None, cost_center: Optional[str] = None,
                    description: str = "", vat=None, number: str = None, user="system", due_days=None,
                    opening=False, _cache=None, _cc_cache=None):
    net = q2(net)
    vat = q2(vat) if vat is not None else vat_of(net)
    gross = net + vat
    cust = session.get(Customer, customer_id)
    number = number or next_number(session, f"INV{date.year}", f"INV-{date.year}", 5)
    lines = [
        {"account": AR_CTRL, "debit": gross, "customer_id": customer_id, "project_id": project_id,
         "description": f"{number} {cust.name_en}"},
        {"account": revenue_account, "credit": net, "project_id": project_id, "cost_center": cost_center,
         "customer_id": customer_id, "description": description},
    ]
    if vat:
        lines.append({"account": VAT_OUT, "credit": vat, "description": f"Output VAT {number}"})
    e = create_entry(session, date=date, description=f"Customer invoice {number} - {cust.name_en}", lines=lines,
                     user=user, source="AR_INVOICE", source_ref=number, post=True, _cache=_cache, _cc_cache=_cc_cache)
    ccid = None
    if cost_center:
        ccid = session.execute(select(CostCenter.id).where(CostCenter.code == cost_center)).scalar()
    doc = Document(number=number, kind="AR_INV", date=date, due_date=date + timedelta(days=due_days if due_days is not None else (cust.terms_days or 30)),
                   customer_id=customer_id, project_id=project_id, cost_center_id=ccid, category=revenue_account,
                   net=net, vat=vat, gross=gross, description=description, is_opening=opening, entry_id=e.id)
    session.add(doc)
    session.flush()
    return doc


def post_ar_credit_note(session, *, invoice: Document, date: date, net, description="Credit note", user="system"):
    net = q2(net)
    vat = vat_of(net)
    gross = net + vat
    number = next_number(session, f"CN{date.year}", f"CN-{date.year}", 5)
    lines = [
        {"account": invoice.category, "debit": net, "project_id": invoice.project_id, "customer_id": invoice.customer_id,
         "description": description},
        {"account": VAT_OUT, "debit": vat, "description": f"Output VAT reversal {number}"},
        {"account": AR_CTRL, "credit": gross, "customer_id": invoice.customer_id, "project_id": invoice.project_id,
         "description": f"{number} against {invoice.number}"},
    ]
    e = create_entry(session, date=date, description=f"Customer credit note {number} against {invoice.number}",
                     lines=lines, user=user, source="AR_CREDIT", source_ref=number, post=True)
    cn = Document(number=number, kind="AR_CN", date=date, customer_id=invoice.customer_id, project_id=invoice.project_id,
                  category=invoice.category, net=net, vat=vat, gross=gross, description=description, entry_id=e.id)
    session.add(cn)
    session.flush()
    session.add(Allocation(invoice_id=invoice.id, credit_doc_id=cn.id, amount=gross, date=date))
    session.flush()
    return cn


def post_receipt(session, *, customer_id: int, date: date, allocations: list, bank_account_id: int,
                 method="TRANSFER", user="system", number=None):
    """allocations: [(invoice Document, amount)]"""
    amount = q2(sum(q2(a) for _, a in allocations))
    number = number or next_number(session, f"RCT{date.year}", f"RCT-{date.year}", 5)
    cust = session.get(Customer, customer_id)
    gl = _bank_gl(session, bank_account_id)
    e = create_entry(session, date=date, description=f"Receipt {number} - {cust.name_en}", user=user,
                     lines=[{"account": gl, "debit": amount, "bank_account_id": bank_account_id,
                             "customer_id": customer_id, "description": number},
                            {"account": AR_CTRL, "credit": amount, "customer_id": customer_id,
                             "description": f"{number} settles " + ",".join(i.number for i, _ in allocations)}],
                     source="AR_RECEIPT", source_ref=number, post=True)
    pay = Payment(number=number, kind="AR_RECEIPT", date=date, customer_id=customer_id,
                  bank_account_id=bank_account_id, amount=amount, method=method, entry_id=e.id)
    session.add(pay)
    session.flush()
    for inv, amt in allocations:
        session.add(Allocation(invoice_id=inv.id, payment_id=pay.id, amount=q2(amt), date=date))
    session.flush()
    return pay


# ---------------------------------------------------------------------------------- AP documents
def post_ap_invoice(session, *, supplier_id: int, date: date, net, debit_account: str,
                    project_id=None, cost_center=None, description="", vat=None, number=None, user="system",
                    due_days=None, opening=False, _cache=None, _cc_cache=None):
    """debit_account: expense / inventory / asset account the purchase is charged to."""
    net = q2(net)
    vat = q2(vat) if vat is not None else vat_of(net)
    gross = net + vat
    sup = session.get(Supplier, supplier_id)
    number = number or next_number(session, f"BILL{date.year}", f"BILL-{date.year}", 5)
    lines = [{"account": debit_account, "debit": net, "project_id": project_id, "cost_center": cost_center,
              "supplier_id": supplier_id, "description": description}]
    if vat:
        lines.append({"account": VAT_IN, "debit": vat, "description": f"Input VAT {number}"})
    lines.append({"account": AP_CTRL, "credit": gross, "supplier_id": supplier_id, "project_id": project_id,
                  "description": f"{number} {sup.name_en}"})
    e = create_entry(session, date=date, description=f"Supplier invoice {number} - {sup.name_en}", lines=lines,
                     user=user, source="AP_INVOICE", source_ref=number, post=True, _cache=_cache, _cc_cache=_cc_cache)
    ccid = None
    if cost_center:
        ccid = session.execute(select(CostCenter.id).where(CostCenter.code == cost_center)).scalar()
    doc = Document(number=number, kind="AP_INV", date=date,
                   due_date=date + timedelta(days=due_days if due_days is not None else (sup.terms_days or 30)),
                   supplier_id=supplier_id, project_id=project_id, cost_center_id=ccid, category=debit_account,
                   net=net, vat=vat, gross=gross, description=description, is_opening=opening, entry_id=e.id)
    session.add(doc)
    session.flush()
    return doc


def post_ap_payment(session, *, supplier_id: int, date: date, allocations: list, bank_account_id: int,
                    method="TRANSFER", user="system", number=None):
    amount = q2(sum(q2(a) for _, a in allocations))
    number = number or next_number(session, f"PAY{date.year}", f"PAY-{date.year}", 5)
    sup = session.get(Supplier, supplier_id)
    gl = _bank_gl(session, bank_account_id)
    e = create_entry(session, date=date, description=f"Supplier payment {number} - {sup.name_en}", user=user,
                     lines=[{"account": AP_CTRL, "debit": amount, "supplier_id": supplier_id,
                             "description": f"{number} settles " + ",".join(i.number for i, _ in allocations)},
                            {"account": gl, "credit": amount, "bank_account_id": bank_account_id,
                             "supplier_id": supplier_id, "description": number}],
                     source="AP_PAYMENT", source_ref=number, post=True)
    pay = Payment(number=number, kind="AP_PAYMENT", date=date, supplier_id=supplier_id,
                  bank_account_id=bank_account_id, amount=amount, method=method, entry_id=e.id)
    session.add(pay)
    session.flush()
    for inv, amt in allocations:
        session.add(Allocation(invoice_id=inv.id, payment_id=pay.id, amount=q2(amt), date=date))
    session.flush()
    return pay


def post_ap_debit_note(session, *, invoice: Document, date: date, net, description="Debit note", user="system"):
    net = q2(net)
    vat = vat_of(net)
    gross = net + vat
    number = next_number(session, f"DN{date.year}", f"DN-{date.year}", 5)
    lines = [{"account": AP_CTRL, "debit": gross, "supplier_id": invoice.supplier_id, "description": number},
             {"account": invoice.category, "credit": net, "project_id": invoice.project_id,
              "supplier_id": invoice.supplier_id, "description": description},
             {"account": VAT_IN, "credit": vat, "description": f"Input VAT reversal {number}"}]
    e = create_entry(session, date=date, description=f"Supplier debit note {number} against {invoice.number}",
                     lines=lines, user=user, source="AP_DEBIT", source_ref=number, post=True)
    dn = Document(number=number, kind="AP_DN", date=date, supplier_id=invoice.supplier_id, project_id=invoice.project_id,
                  category=invoice.category, net=net, vat=vat, gross=gross, description=description, entry_id=e.id)
    session.add(dn)
    session.flush()
    session.add(Allocation(invoice_id=invoice.id, credit_doc_id=dn.id, amount=gross, date=date))
    session.flush()
    return dn


# ---------------------------------------------------------------------------------- open items
def open_balances(session: Session, kind: str, as_of: date = None):
    """Return list of (Document, open_amount) for AR_INV/AP_INV with positive balance as of date."""
    docs = session.execute(select(Document).where(Document.kind == kind)).scalars().all()
    q = select(Allocation.invoice_id, func.sum(Allocation.amount)).group_by(Allocation.invoice_id)
    if as_of:
        q = q.where(Allocation.date <= as_of)
    paid = dict(session.execute(q).all())
    out = []
    for d in docs:
        if as_of and d.date > as_of:
            continue
        bal = d.gross - (paid.get(d.id) or D("0"))
        if bal != 0:
            out.append((d, bal))
    return out


# ---------------------------------------------------------------------------------- payroll / misc
def post_payroll(session, *, date: date, lines: list, bank_account_id: int, description: str, user="system"):
    """lines: [{'account','amount','project_id','cost_center'}] debits; credits bank with total."""
    total = q2(sum(q2(l["amount"]) for l in lines))
    gl = _bank_gl(session, bank_account_id)
    jl = [{"account": l["account"], "debit": q2(l["amount"]), "project_id": l.get("project_id"),
           "cost_center": l.get("cost_center"), "description": l.get("description", "Payroll")} for l in lines]
    jl.append({"account": gl, "credit": total, "bank_account_id": bank_account_id, "description": "WPS payroll transfer"})
    return create_entry(session, date=date, description=description, lines=jl, user=user, source="PAYROLL", post=True)


def post_bank_transfer(session, *, date, from_bank_id, to_bank_id, amount, user="system", description="Bank transfer"):
    f, t = session.get(BankAccount, from_bank_id), session.get(BankAccount, to_bank_id)
    return create_entry(session, date=date, description=f"{description}: {f.name} to {t.name}", user=user,
                        lines=[{"account": t.gl_code, "debit": q2(amount), "bank_account_id": t.id},
                               {"account": f.gl_code, "credit": q2(amount), "bank_account_id": f.id}],
                        source="TRANSFER", post=True)


# ---------------------------------------------------------------------------------- inventory
def inventory_receipt_movement(session, item: InventoryItem, date, qty, value, entry_id, reference):
    session.add(InventoryMovement(item_id=item.id, date=date, kind="RECEIPT", qty=qty, value=q2(value),
                                  entry_id=entry_id, reference=reference))


def post_inventory_issue(session, *, item: InventoryItem, date, qty, value, project_id, cost_center=None, user="system"):
    value = q2(value)
    e = create_entry(session, date=date, description=f"Material issue to project - {item.name_en}",
                     lines=[{"account": "5101", "debit": value, "project_id": project_id, "cost_center": cost_center,
                             "description": item.name_en},
                            {"account": item.gl_code, "credit": value, "project_id": project_id,
                             "description": item.name_en}],
                     user=user, source="INV_ISSUE", post=True)
    session.add(InventoryMovement(item_id=item.id, date=date, kind="ISSUE", qty=-abs(qty), value=-value,
                                  project_id=project_id, entry_id=e.id, reference=e.ref))
    return e


# ---------------------------------------------------------------------------------- fixed assets
def monthly_depreciation(asset: FixedAsset, year: int, month: int, accum_to_date: Decimal) -> Decimal:
    """Depreciation for one month. SL: (cost - salvage)/life. DB: NBV * rate/12 floored at salvage."""
    base = asset.cost - asset.salvage
    remaining = base - accum_to_date
    if remaining <= 0 or date(year, month, 28) < asset.acquisition_date.replace(day=1):
        return D("0.00")
    if asset.method == "DB":
        nbv = asset.cost - accum_to_date
        amt = q2(nbv * D(str(asset.db_rate)) / 12)
    else:
        amt = q2(base / asset.life_months)
    return min(amt, remaining)


def run_depreciation(session: Session, year: int, month: int, user="system", only_post=True):
    """Post a depreciation journal for the month. Uses accumulated depreciation to date from the register."""
    existing = session.execute(select(DepreciationLine).where(DepreciationLine.year == year,
                                                              DepreciationLine.month == month)).scalars().first()
    if existing:
        raise AccountingError(f"Depreciation for {year}-{month:02d} already posted.")
    last_day = (date(year + (month == 12), (month % 12) + 1, 1) - timedelta(days=1))
    assets = session.execute(select(FixedAsset).where(FixedAsset.status == "ACTIVE")).scalars().all()
    paid = dict(session.execute(select(DepreciationLine.asset_id, func.sum(DepreciationLine.amount))
                                .group_by(DepreciationLine.asset_id)).all())
    items, per_cat = [], {}
    for a in assets:
        if a.acquisition_date > last_day:
            continue
        # depreciation starts the month after acquisition (full-month convention)
        if (a.acquisition_date.year, a.acquisition_date.month) >= (year, month):
            continue
        accum = a.opening_accum + (paid.get(a.id) or D("0"))
        amt = monthly_depreciation(a, year, month, accum)
        if amt > 0:
            items.append((a, amt))
    if not items:
        return None
    lines = []
    cat_tot = {}
    for a, amt in items:
        key = (a.category.accum_account, a.cost_center_id)
        cat_tot[key] = cat_tot.get(key, D("0")) + amt
    total = sum(cat_tot.values())
    for (acc, ccid), amt in cat_tot.items():
        lines.append({"account": "6901", "debit": amt, "cost_center_id": ccid, "description": f"Depreciation {acc}"})
        lines.append({"account": acc, "credit": amt, "description": "Depreciation"})
    e = create_entry(session, date=last_day, description=f"Depreciation charge {year}-{month:02d}", lines=lines,
                     user=user, source="DEPRECIATION", post=True)
    for a, amt in items:
        session.add(DepreciationLine(asset_id=a.id, year=year, month=month, amount=amt, entry_id=e.id))
    session.flush()
    return e


def dispose_asset(session, asset: FixedAsset, date: date, proceeds, user="system", bank_account_id=None):
    proceeds = q2(proceeds)
    dep = session.execute(select(func.sum(DepreciationLine.amount)).where(DepreciationLine.asset_id == asset.id)).scalar() or D("0")
    accum = asset.opening_accum + dep
    nbv = asset.cost - accum
    gain = proceeds - nbv
    gl = _bank_gl(session, bank_account_id)
    lines = [{"account": asset.category.accum_account, "debit": accum, "description": f"Disposal {asset.code}"},
             {"account": asset.category.cost_account, "credit": asset.cost, "description": f"Disposal {asset.code}"}]
    if proceeds:
        lines.append({"account": gl, "debit": proceeds, "bank_account_id": bank_account_id})
    if gain > 0:
        lines.append({"account": "7101", "credit": gain, "description": "Gain on disposal"})
    elif gain < 0:
        lines.append({"account": "7106", "debit": -gain, "description": "Loss on disposal"})
    lines = [l for l in lines if (l.get("debit") or l.get("credit"))]
    e = create_entry(session, date=date, description=f"Disposal of asset {asset.code} {asset.name}", lines=lines,
                     user=user, source="ASSET_DISPOSAL", post=True)
    asset.status = "DISPOSED"
    asset.disposal_date = date
    asset.disposal_proceeds = proceeds
    return e, gain


# ---------------------------------------------------------------------------------- recurring
def run_recurring(session: Session, recurring: RecurringEntry, year: int, month: int, user="system"):
    lines = json.loads(recurring.lines_json)
    day = min(recurring.day, 28)
    d = date(year, month, day)
    if recurring.start_date and d < recurring.start_date:
        return None
    if recurring.end_date and d > recurring.end_date:
        return None
    e = create_entry(session, date=d, description=f"{recurring.description} ({year}-{month:02d})", lines=lines,
                     user=user, source="RECURRING", source_ref=recurring.name, post=True)
    recurring.last_run = d
    return e
