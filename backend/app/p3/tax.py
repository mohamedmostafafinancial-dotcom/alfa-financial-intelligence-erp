"""Module C: Saudi tax and compliance intelligence.

All rates come from p3_tax_config (effective-dated). The seeded defaults carry a source note and are
UNVERIFIED until a person records verified_by: reports show that flag. ZATCA Phase 2 is an
architecture + local workflow only. There is no live connection, no signing, and no claim of
certification. See ZatcaClient for the transport boundary."""
import re
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select

from .. import models as m
from ..accounting import audit as audit_log
from ..ledger import balance
from ..p2 import compliance as c2
from . import models as t

D = Decimal
ZERO = D("0.00")
SRC_WHT = "ZATCA Simplified Guideline for Tax Withholding (zatca.gov.sa), rates as published; confirm current version"
SRC_VAT = "Saudi VAT Law / ZATCA: standard rate; confirm current rate"
SRC_ZAKAT = "ZATCA Zakat By-Law: zakat rate on the zakat base; confirm current rule"
DEFAULTS = [
    ("vat.standard_rate", "0.15", SRC_VAT),
    ("zakat.rate", "0.025", SRC_ZAKAT),
    ("wht.non_resident.management_fees", "0.20", SRC_WHT),
    ("wht.non_resident.royalties", "0.15", SRC_WHT),
    ("wht.non_resident.technical_services", "0.05", SRC_WHT),
    ("wht.non_resident.rent", "0.05", SRC_WHT),
    ("wht.non_resident.dividends", "0.05", SRC_WHT),
    ("wht.non_resident.interest", "0.05", SRC_WHT),
    ("wht.non_resident.air_freight_tickets", "0.05", SRC_WHT),
    ("wht.non_resident.other", "0.15", SRC_WHT),
    ("wht.resident.any", "0", "Resident payees: no domestic WHT in the default configuration; confirm"),
]


def q2(x):
    return D(str(x)).quantize(D("0.01"), rounding=ROUND_HALF_UP)


class TaxError(Exception):
    pass


def seed_defaults(session, tenant="default", effective=date(2020, 7, 1)):
    have = {r.key for r in session.execute(select(t.TaxConfig).where(t.TaxConfig.tenant_id == tenant)).scalars()}
    for k, v, src in DEFAULTS:
        if k not in have:
            session.add(t.TaxConfig(key=k, value=v, effective_from=effective, source_note=src, tenant_id=tenant))
    session.flush()


def rate(session, key, on: date, tenant="default"):
    row = session.execute(select(t.TaxConfig).where(t.TaxConfig.key == key, t.TaxConfig.tenant_id == tenant,
                                                    t.TaxConfig.effective_from <= on)
                          .order_by(t.TaxConfig.effective_from.desc())).scalars().first()
    if row is None:
        raise TaxError("no configured rate for %s on %s" % (key, on))
    return D(row.value)


def set_rate(session, key, value, effective_from, source_note, user, tenant="default"):
    session.add(t.TaxConfig(key=key, value=str(value), effective_from=effective_from, source_note=source_note,
                            tenant_id=tenant))
    audit_log(session, user, "TAX_RATE_SET", "p3_tax_config", key, dict(value=str(value), effective_from=str(effective_from)))
    session.flush()


def verify_rate(session, key, effective_from, user, tenant="default"):
    row = session.execute(select(t.TaxConfig).where(t.TaxConfig.key == key, t.TaxConfig.effective_from == effective_from,
                                                    t.TaxConfig.tenant_id == tenant)).scalars().first()
    row.verified_by = user
    audit_log(session, user, "TAX_RATE_VERIFIED", "p3_tax_config", key)


def unverified_rates(session, tenant="default"):
    return [r.key for r in session.execute(select(t.TaxConfig).where(t.TaxConfig.tenant_id == tenant,
                                                                      t.TaxConfig.verified_by.is_(None))).scalars()]


# ---- VAT -----------------------------------------------------------------------------------------------
VAT_RE = re.compile(r"3\d{13}3")


def validate_tax_invoice(inv: dict, vat_rate, seen_numbers=None):
    """inv: {number, date, seller_vat, buyer_vat?, lines:[{net, vat}], net, vat, gross, kind}. Returns issues."""
    issues = []
    if not inv.get("number"):
        issues.append("Invoice number missing")
    if seen_numbers is not None and inv.get("number") in seen_numbers:
        issues.append("Duplicate invoice number")
    if not VAT_RE.fullmatch(str(inv.get("seller_vat", ""))):
        issues.append("Seller VAT number must be 15 digits starting and ending with 3")
    if inv.get("buyer_vat") and not VAT_RE.fullmatch(str(inv["buyer_vat"])):
        issues.append("Buyer VAT number is malformed")
    net, vat, gross = D(str(inv["net"])), D(str(inv["vat"])), D(str(inv["gross"]))
    if net + vat != gross:
        issues.append("Net + VAT does not equal gross")
    if inv["kind"] in ("AR_CN", "AP_DN", "CREDIT_NOTE", "DEBIT_NOTE") and not inv.get("original_ref"):
        issues.append("Credit/debit note must reference the original invoice")
    if inv.get("lines"):
        ln = sum((D(str(l["net"])) for l in inv["lines"]), D("0"))
        lv = sum((D(str(l["vat"])) for l in inv["lines"]), D("0"))
        if ln != net or lv != vat:
            issues.append("Line totals do not match header totals")
    expected = q2(net * D(str(vat_rate)))
    if inv.get("vat_category", "S") == "S" and abs(expected - vat) > D("0.05"):
        issues.append("VAT %s differs from %s at the configured rate" % (vat, expected))
    return issues


def vat_return(session, start: date, end: date, tenant="default"):
    docs = session.execute(select(m.Document).where(m.Document.status == "POSTED", m.Document.date >= start,
                                                    m.Document.date <= end)).scalars().all()
    sign = {"AR_INV": 1, "AR_CN": -1, "AP_INV": 1, "AP_DN": -1}
    out_net = sum((D(d.net) * sign[d.kind] for d in docs if d.kind.startswith("AR")), ZERO)
    out_vat = sum((D(d.vat) * sign[d.kind] for d in docs if d.kind.startswith("AR")), ZERO)
    in_net = sum((D(d.net) * sign[d.kind] for d in docs if d.kind.startswith("AP")), ZERO)
    in_vat = sum((D(d.vat) * sign[d.kind] for d in docs if d.kind.startswith("AP")), ZERO)
    return dict(period=(str(start), str(end)), output_net=out_net, output_vat=out_vat, input_net=in_net, input_vat=in_vat,
                net_vat_payable=out_vat - in_vat, documents=len(docs))


def vat_exceptions(session, start: date, end: date, tenant="default"):
    rate_ = rate(session, "vat.standard_rate", end, tenant)
    docs = session.execute(select(m.Document).where(m.Document.status == "POSTED", m.Document.date >= start,
                                                    m.Document.date <= end)).scalars().all()
    out = []
    for d in docs:
        net, vat = D(d.net), D(d.vat)
        if net + vat != D(d.gross):
            out.append(dict(number=d.number, issue="net+vat != gross"))
        if vat != ZERO and abs(q2(net * rate_) - vat) > D("0.05"):
            out.append(dict(number=d.number, issue="vat differs from %s%% of net" % (rate_ * 100)))
        if vat == ZERO and net != ZERO:
            out.append(dict(number=d.number, issue="zero-rated or exempt: confirm category"))
    return out


# ---- Zakat (framework) ---------------------------------------------------------------------------------
def zakat_calc(positive: dict, deductions: dict, adjusted_net_income, rate_, adjustments: dict = None):
    """Framework: zakat base = sources + adjustments - deductions. The charge is on the greater of the base
    and adjusted net income (ANI floor), at the configured rate. Every schedule line is returned for
    working papers. The classification of each balance into positive/deduction is the user's input."""
    adjustments = adjustments or {}
    pos = sum((D(str(v)) for v in positive.values()), D("0")) + sum((D(str(v)) for v in adjustments.values()), D("0"))
    ded = sum((D(str(v)) for v in deductions.values()), D("0"))
    base = pos - ded
    ani = D(str(adjusted_net_income))
    charged = max(base, ani)
    return dict(sources=positive, adjustments=adjustments, deductions=deductions, base=q2(base), adjusted_net_income=q2(ani),
                charged_on=q2(charged), rate=D(str(rate_)), zakat=q2(max(charged, D("0")) * D(str(rate_))),
                basis="ANI floor applied" if ani > base else "zakat base")


def zakat_reconciliation(zakat_due, zakat_in_gl, paid=0):
    diff = q2(D(str(zakat_due)) - D(str(zakat_in_gl)))
    return dict(due=q2(zakat_due), recorded=q2(zakat_in_gl), difference=diff, paid=q2(paid),
                payable_after_payments=q2(D(str(zakat_due)) - D(str(paid))), reconciled=diff == 0)


# ---- Withholding tax -----------------------------------------------------------------------------------
PAYMENT_TYPES = ("management_fees", "royalties", "technical_services", "rent", "dividends", "interest",
                 "air_freight_tickets", "other")


def wht_rate(session, payment_type, resident: bool, on: date, tenant="default"):
    if resident:
        return rate(session, "wht.resident.any", on, tenant)
    if payment_type not in PAYMENT_TYPES:
        raise TaxError("unknown payment type %s" % payment_type)
    return rate(session, "wht.non_resident." + payment_type, on, tenant)


def wht_calc(session, gross, payment_type, resident, on: date, grossed_up=False, tenant="default"):
    r = wht_rate(session, payment_type, resident, on, tenant)
    g = D(str(gross))
    if grossed_up:     # net amount agreed; tax borne by payer
        total = g / (1 - r) if r < 1 else g
        return dict(rate=r, gross=q2(total), withheld=q2(total * r), net_paid=q2(g))
    return dict(rate=r, gross=q2(g), withheld=q2(g * r), net_paid=q2(g - g * r))


def wht_monthly_report(payments: list, session, tenant="default"):
    """payments: [{date, vendor, payment_type, resident, gross, withheld?}] -> by month with expected vs withheld."""
    by = defaultdict(lambda: dict(gross=ZERO, expected=ZERO, withheld=ZERO))
    for p in payments:
        d = p["date"]
        calc = wht_calc(session, p["gross"], p["payment_type"], p["resident"], d, tenant=tenant)
        k = "%04d-%02d" % (d.year, d.month)
        by[k]["gross"] += calc["gross"]
        by[k]["expected"] += calc["withheld"]
        by[k]["withheld"] += q2(p.get("withheld", calc["withheld"]))
    return [dict(month=k, **v, difference=v["withheld"] - v["expected"]) for k, v in sorted(by.items())]


def wht_reconciliation(withheld_per_report, gl_balance_2109):
    diff = q2(D(str(withheld_per_report)) - D(str(gl_balance_2109)))
    return dict(report=q2(withheld_per_report), gl=q2(gl_balance_2109), difference=diff, reconciled=diff == 0)


# ---- ZATCA Phase 2 architecture (no live connection) -------------------------------------------------------
class ZatcaClient:
    """Transport boundary. The default implementation refuses to talk to the network: a real client
    (onboarding CSID, signed invoices, clearance/reporting calls) must be written against ZATCA's
    developer-portal specifications and verified in the sandbox before any production claim."""
    def submit(self, mode: str, invoice_xml: str) -> dict:
        raise NotImplementedError("No ZATCA transport is configured: not connected")


class SandboxStub(ZatcaClient):
    """Deterministic in-process stub for tests only. It performs the local validation and returns a
    simulated status. A simulated ACCEPTED does NOT mean ZATCA accepted anything."""
    def __init__(self, fail_numbers=()):
        self.fail = set(fail_numbers)

    def submit(self, mode, invoice_xml):
        issues = c2.validate_xml(invoice_xml)
        if issues:
            return dict(status="REJECTED", error="; ".join(issues))
        m_ = re.search(r"<cbc:ID>([^<]+)</cbc:ID>", invoice_xml)
        if m_ and m_.group(1) in self.fail:
            raise ConnectionError("simulated transport failure")
        return dict(status="ACCEPTED", simulated=True)


def queue_submission(session, invoice_number, mode, tenant="default"):
    if mode not in ("CLEARANCE", "REPORTING"):
        raise TaxError("mode must be CLEARANCE (B2B) or REPORTING (B2C simplified)")
    s = t.ZatcaSubmission(invoice_number=invoice_number, mode=mode, tenant_id=tenant)
    session.add(s)
    session.flush()
    return s


def process_queue(session, client: ZatcaClient, xml_lookup, max_attempts=3, tenant="default"):
    """Run QUEUED/FAILED submissions through the client. Transport errors increment attempts and are
    logged; after max_attempts the item stays FAILED for manual action."""
    done = []
    q = select(t.ZatcaSubmission).where(t.ZatcaSubmission.tenant_id == tenant,
                                         t.ZatcaSubmission.status.in_(("QUEUED", "FAILED")),
                                         t.ZatcaSubmission.attempts < max_attempts)
    for s in session.execute(q).scalars().all():
        s.attempts += 1
        s.updated_at = datetime.utcnow()
        try:
            res = client.submit(s.mode, xml_lookup(s.invoice_number))
            s.status, s.last_error = res["status"], res.get("error")
        except Exception as e:     # noqa: BLE001 - any transport failure is logged, never swallowed silently
            s.status, s.last_error = "FAILED", "%s: %s" % (type(e).__name__, e)
        done.append((s.invoice_number, s.status))
    session.flush()
    return done


def failed_submissions(session, tenant="default"):
    return [dict(invoice=s.invoice_number, mode=s.mode, attempts=s.attempts, error=s.last_error, status=s.status)
            for s in session.execute(select(t.ZatcaSubmission).where(t.ZatcaSubmission.tenant_id == tenant,
                                     t.ZatcaSubmission.status.in_(("FAILED", "REJECTED")))).scalars()]


def connection_status(session, tenant="default"):
    cn = session.execute(select(t.ZatcaConnection).where(t.ZatcaConnection.tenant_id == tenant)).scalars().first()
    if cn is None:
        return dict(configured=False, production_certified=False, message="No connection configured")
    return dict(configured=True, environment=cn.environment, onboarded=cn.onboarded, production_certified=False,
                message="Certification is never inferred by this system; it requires successful ZATCA onboarding "
                        "and verified production submissions recorded by an operator")
