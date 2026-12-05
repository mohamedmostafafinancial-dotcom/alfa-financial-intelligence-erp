"""Saudi compliance: VAT, withholding tax, zakat working paper, e-invoicing READINESS (UBL-style XML,
TLV QR), XML and QR validation, and VAT / zakat reconciliations.

IMPORTANT: this module generates and validates documents locally. It does NOT connect to ZATCA (Fatoora),
does not sign invoices (no cryptographic stamp), and does not clear or report invoices. Do not describe it
as a live ZATCA integration."""
import base64
import re
import uuid as uuidlib
import xml.etree.ElementTree as ET
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select

from .. import models as m
from ..ledger import balance, balances_by_account
from . import models as p
from .core import D, ZERO, q2

SELLER_NAME = "ALFA Integrated Services Company"
SELLER_NAME_AR = "شركة ألفا للخدمات المتكاملة"
SELLER_VAT = "399999999900003"   # fictional, ZATCA documentation-style sample number
NS = {"inv": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
      "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
      "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"}


# ---- TLV QR (ZATCA simplified invoice, phase 1 tags 1-5) -----------------------------------------------------
def tlv_encode(seller, vat_no, ts, total, vat) -> str:
    out = b""
    for tag, val in enumerate([seller, vat_no, ts, str(total), str(vat)], 1):
        b = val.encode("utf-8")
        if len(b) > 255:
            raise ValueError("TLV value too long")
        out += bytes([tag, len(b)]) + b
    return base64.b64encode(out).decode()


def tlv_decode(b64: str) -> dict:
    raw = base64.b64decode(b64, validate=True)
    i, out = 0, {}
    while i < len(raw):
        tag, ln = raw[i], raw[i + 1]
        out[tag] = raw[i + 2:i + 2 + ln].decode("utf-8")
        i += 2 + ln
    return out


def build_xml(number, issue_dt: datetime, seller, seller_vat, buyer, net, vat, total, inv_uuid=None, buyer_vat=None) -> str:
    u = inv_uuid or str(uuidlib.uuid5(uuidlib.NAMESPACE_URL, "alfa-demo/" + number))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="{NS['inv']}" xmlns:cac="{NS['cac']}" xmlns:cbc="{NS['cbc']}">
  <cbc:ProfileID>reporting:1.0</cbc:ProfileID>
  <cbc:ID>{number}</cbc:ID>
  <cbc:UUID>{u}</cbc:UUID>
  <cbc:IssueDate>{issue_dt:%Y-%m-%d}</cbc:IssueDate>
  <cbc:IssueTime>{issue_dt:%H:%M:%S}</cbc:IssueTime>
  <cbc:InvoiceTypeCode name="0200000">388</cbc:InvoiceTypeCode>
  <cbc:DocumentCurrencyCode>SAR</cbc:DocumentCurrencyCode>
  <cac:AccountingSupplierParty><cac:Party>
    <cac:PartyTaxScheme><cbc:CompanyID>{seller_vat}</cbc:CompanyID><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme>
    <cac:PartyLegalEntity><cbc:RegistrationName>{seller}</cbc:RegistrationName></cac:PartyLegalEntity>
  </cac:Party></cac:AccountingSupplierParty>
  <cac:AccountingCustomerParty><cac:Party>
    {f'<cac:PartyTaxScheme><cbc:CompanyID>{buyer_vat}</cbc:CompanyID><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme>' if buyer_vat else ''}
    <cac:PartyLegalEntity><cbc:RegistrationName>{buyer}</cbc:RegistrationName></cac:PartyLegalEntity>
  </cac:Party></cac:AccountingCustomerParty>
  <cac:TaxTotal><cbc:TaxAmount currencyID="SAR">{vat}</cbc:TaxAmount></cac:TaxTotal>
  <cac:LegalMonetaryTotal>
    <cbc:TaxExclusiveAmount currencyID="SAR">{net}</cbc:TaxExclusiveAmount>
    <cbc:TaxInclusiveAmount currencyID="SAR">{total}</cbc:TaxInclusiveAmount>
    <cbc:PayableAmount currencyID="SAR">{total}</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>
</Invoice>"""


REQUIRED = ["cbc:ID", "cbc:UUID", "cbc:IssueDate", "cbc:IssueTime", "cbc:InvoiceTypeCode", "cbc:DocumentCurrencyCode",
            "cac:AccountingSupplierParty/cac:Party/cac:PartyTaxScheme/cbc:CompanyID",
            "cac:AccountingSupplierParty/cac:Party/cac:PartyLegalEntity/cbc:RegistrationName",
            "cac:AccountingCustomerParty/cac:Party/cac:PartyLegalEntity/cbc:RegistrationName",
            "cac:TaxTotal/cbc:TaxAmount", "cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount",
            "cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount", "cac:LegalMonetaryTotal/cbc:PayableAmount"]


def validate_xml(xml_text: str) -> list:
    """Return a list of issue strings (empty = passes these local checks). Not the official ZATCA validator."""
    issues = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        return [f"XML is not well-formed: {e}"]
    if root.tag != "{%s}Invoice" % NS["inv"]:
        issues.append("Root element must be Invoice (UBL 2.1 namespace).")
    vals = {}
    for path in REQUIRED:
        el = root.find(path, NS)
        if el is None or not (el.text or "").strip():
            issues.append(f"Missing required element {path}")
        else:
            vals[path] = el.text.strip()
    if "cbc:UUID" in vals:
        try:
            uuidlib.UUID(vals["cbc:UUID"])
        except ValueError:
            issues.append("UUID is not a valid UUID.")
    vat_no = vals.get("cac:AccountingSupplierParty/cac:Party/cac:PartyTaxScheme/cbc:CompanyID", "")
    if vat_no and not re.fullmatch(r"3\d{13}3", vat_no):
        issues.append("Seller VAT number must be 15 digits starting and ending with 3.")
    try:
        net = D(vals["cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount"]); vat = D(vals["cac:TaxTotal/cbc:TaxAmount"])
        tot = D(vals["cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount"])
        if net + vat != tot:
            issues.append(f"Totals do not add up: {net} + {vat} != {tot}")
        if abs(q2(net * D("0.15")) - vat) > D("0.05"):
            issues.append("VAT is not 15% of the taxable amount.")
    except KeyError:
        pass
    except Exception:
        issues.append("Monetary amounts are not numeric.")
    if "cbc:IssueDate" in vals and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", vals["cbc:IssueDate"]):
        issues.append("IssueDate must be YYYY-MM-DD.")
    return issues


def validate_qr(b64: str, xml_text: str) -> list:
    issues = []
    try:
        t = tlv_decode(b64)
    except Exception as e:
        return [f"QR payload is not valid Base64/TLV: {e}"]
    for tag in range(1, 6):
        if tag not in t:
            issues.append(f"QR is missing tag {tag}")
    if issues:
        return issues
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return ["Cannot compare QR: invoice XML is not well-formed."]
    g = lambda path: (root.find(path, NS).text if root.find(path, NS) is not None else "")
    if t[1] != g("cac:AccountingSupplierParty/cac:Party/cac:PartyLegalEntity/cbc:RegistrationName"):
        issues.append("QR seller name differs from XML.")
    if t[2] != g("cac:AccountingSupplierParty/cac:Party/cac:PartyTaxScheme/cbc:CompanyID"):
        issues.append("QR VAT number differs from XML.")
    if D(t[4]) != D(g("cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount")):
        issues.append("QR total differs from XML.")
    if D(t[5]) != D(g("cac:TaxTotal/cbc:TaxAmount")):
        issues.append("QR VAT amount differs from XML.")
    if not t[3].startswith(g("cbc:IssueDate")):
        issues.append("QR timestamp date differs from XML issue date.")
    return issues


def generate_einvoices(session, limit=25):
    """Create e-invoice artefacts (XML + QR) for the first `limit` Phase 1 sales invoices. Idempotent."""
    n = 0
    for d in session.execute(select(m.Document).where(m.Document.kind == "AR_INV").order_by(m.Document.date, m.Document.number).limit(limit)).scalars():
        if session.execute(select(p.EInvoice).where(p.EInvoice.number == d.number)).first():
            continue
        ts = datetime(d.date.year, d.date.month, d.date.day, 10, 0, 0)
        buyer = d.customer.name_en if d.customer else "Customer"
        xml = build_xml(d.number, ts, SELLER_NAME, SELLER_VAT, buyer, q2(d.net), q2(d.vat), q2(d.gross),
                        buyer_vat=getattr(d.customer, "vat_no", None))
        qr = tlv_encode(SELLER_NAME, SELLER_VAT, ts.strftime("%Y-%m-%dT%H:%M:%SZ"), q2(d.gross), q2(d.vat))
        session.add(p.EInvoice(number=d.number, issue_dt=ts, seller_name=SELLER_NAME, seller_vat=SELLER_VAT,
                               buyer_name=buyer, net=q2(d.net), vat=q2(d.vat), total=q2(d.gross), xml=xml, qr_b64=qr))
        n += 1
    session.flush()
    return n


def einvoice_readiness(session):
    rows, ok = [], 0
    for e in session.execute(select(p.EInvoice).order_by(p.EInvoice.number)).scalars():
        xi, qi = validate_xml(e.xml), validate_qr(e.qr_b64, e.xml)
        status = "PASS" if not xi and not qi else "FAIL"
        ok += status == "PASS"
        rows.append(dict(number=e.number, issue_date=e.issue_dt.date(), total=D(e.total), xml_issues="; ".join(xi) or "-",
                         qr_issues="; ".join(qi) or "-", status=status, submission=e.status))
    return dict(rows=rows, passed=ok, total=len(rows), score=ok / len(rows) if rows else 0.0,
                disclaimer="Local readiness checks only. Not submitted to ZATCA; no cryptographic stamp; no clearance or reporting.")


# ---- VAT ---------------------------------------------------------------------------------------------------------------
def vat_reconciliation(session, year=2025):
    """Sub-ledger VAT (document register) vs the VAT lines of the journals those documents posted."""
    from sqlalchemy import func, type_coerce
    from ..db import Money
    m.Money = Money
    up = date(year, 12, 31)
    docs = session.execute(select(m.Document).where(m.Document.status == "POSTED", m.Document.date <= up)).scalars().all()
    rows = []
    for label, kinds, acct, sign in (("Output VAT: sales invoices less credit notes", ("AR_INV", "AR_CN"), "2201", -1),
                                     ("Input VAT: purchase invoices less debit notes", ("AP_INV", "AP_DN"), "1404", 1)):
        sub = sum((D(d.vat) * (1 if d.kind == kinds[0] else -1) for d in docs if d.kind in kinds), ZERO)
        ids = [d.entry_id for d in docs if d.kind in kinds and d.entry_id]
        gl = D(session.execute(select(type_coerce(func.coalesce(func.sum(m.JournalLine.debit - m.JournalLine.credit), 0), Money))
                               .join(m.Account, m.Account.id == m.JournalLine.account_id)
                               .where(m.JournalLine.entry_id.in_(ids), m.Account.code == acct)).scalar())
        rows.append(dict(item=label, subledger=sub, gl=gl * sign, difference=sub - gl * sign))
    return dict(rows=rows, note="Document register versus the GL lines posted by those same documents. "
                                "A non-zero line means a document and its journal disagree.")


# ---- WHT ----------------------------------------------------------------------------------------------------------------
WHT_RATES = {"Royalties": 15.0, "Technical services": 5.0, "Management fees": 20.0, "Interest": 5.0, "Rent": 5.0,
             "Dividends": 5.0, "Other services": 15.0}


def wht_summary(session):
    by = {}
    for w in session.execute(select(p.WhtRecord).order_by(p.WhtRecord.date)).scalars():
        calc = q2(D(w.gross) * D(str(w.rate_pct)) / D("100"))
        r = by.setdefault(w.payment_type, dict(type=w.payment_type, gross=ZERO, withheld=ZERO, expected=ZERO, rate=w.rate_pct, difference=ZERO))
        r["gross"] += D(w.gross); r["withheld"] += D(w.withheld); r["expected"] += calc
        r["difference"] = r["withheld"] - r["expected"]
    rows = sorted(by.values(), key=lambda r: r["type"])
    return dict(rows=rows, total_gross=sum((r["gross"] for r in rows), ZERO), total_withheld=sum((r["withheld"] for r in rows), ZERO),
                total_difference=sum((r["difference"] for r in rows), ZERO))


# ---- Zakat --------------------------------------------------------------------------------------------------------------------
def zakat_working_paper(session, year=2025):
    up = date(year, 12, 31)
    bs = balances_by_account(session, upto=up)
    s = lambda subs: sum((b for c, (_, _, t, st, b) in bs.items() if st in subs), ZERO)
    equity_pre = -sum((b for c, (_, _, t, st, b) in bs.items() if t == "EQUITY"), ZERO)
    pl = balances_by_account(session, upto=up, since=date(year, 1, 1), side="c")
    net_profit = sum((b for c, (_, _, t, st, b) in pl.items() if t in m.PL_TYPES), ZERO)
    zakat_expense = -sum((b for c, (_, _, t, st, b) in pl.items() if t == "ZAKAT_TAX"), ZERO)
    adjusted_profit = net_profit + zakat_expense   # add back zakat expense (not deductible)
    loans_total = -s(["loan"])
    noncurrent_loans = q2(loans_total * D("0.8"))
    eosb = -s(["provision"])
    sources = [("Opening equity (share capital, reserves, retained earnings)", equity_pre),
               ("Adjusted net profit for the year", adjusted_profit),
               ("Non-current loans (80% of loan balances)", noncurrent_loans),
               ("Provisions (end-of-service, leave)", eosb)]
    ppe = s(["ppe_cost", "ppe_accum", "wip"])
    intang = s(["intangible"])
    other_nc = s(["other_noncurrent"])
    deductions = [("Net property, plant and equipment", ppe), ("Intangible assets", intang), ("Other non-current assets (deposits, ROU)", other_nc)]
    base = sum((x for _, x in sources), ZERO) - sum((x for _, x in deductions), ZERO)
    zakat_rate = D("0.025")
    zakat_due = q2(max(base, adjusted_profit) * zakat_rate)
    return dict(sources=sources, deductions=deductions, zakat_base=q2(base), adjusted_profit=q2(adjusted_profit),
                charged_on=q2(max(base, adjusted_profit)), rate=zakat_rate, zakat_due=zakat_due,
                zakat_expense_in_gl=q2(zakat_expense), difference=q2(zakat_due - zakat_expense),
                note="Simplified working paper for demonstration. The Saudi/GCC-owned share, the exact ZATCA base rules "
                     "and the filing are not implemented; no ZATCA filing is made.")
