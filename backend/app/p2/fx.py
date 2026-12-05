"""Multi-currency accounting (IAS 21): rates, transaction posting in functional currency,
realized FX on settlement, unrealized FX on revaluation of monetary items, and translation of a
foreign operation into the reporting currency (SAR)."""
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as p
from .core import D, ZERO, acct_info, q2, PL_TYPES

REPORTING_CCY = "SAR"


class P2Error(Exception):
    pass


def get_rate(session: Session, ccy: str, on: date, kind: str = "SPOT") -> float:
    """SAR per 1 unit of ccy, latest rate on or before `on`."""
    if ccy == REPORTING_CCY:
        return 1.0
    r = session.execute(select(p.FxRate).where(p.FxRate.ccy == ccy, p.FxRate.kind == kind,
                                               p.FxRate.date <= on).order_by(p.FxRate.date.desc())).scalars().first()
    if not r:
        raise P2Error(f"No {kind} rate for {ccy} on or before {on}")
    return r.rate_to_sar


def cross_rate(session, from_ccy: str, to_ccy: str, on: date, kind: str = "SPOT") -> float:
    """to_ccy per 1 from_ccy (via SAR)."""
    if from_ccy == to_ccy:
        return 1.0
    return get_rate(session, from_ccy, on, kind) / get_rate(session, to_ccy, on, kind)


def set_rate(session, on: date, ccy: str, rate: float, kind="SPOT", source="configured"):
    if ccy not in p.CURRENCIES or ccy == REPORTING_CCY:
        raise P2Error("Rates can be set for USD, EUR, GBP, EGP (SAR is the base).")
    if rate <= 0:
        raise P2Error("Rate must be positive.")
    row = session.execute(select(p.FxRate).where(p.FxRate.date == on, p.FxRate.ccy == ccy,
                                                 p.FxRate.kind == kind)).scalars().first()
    if row:
        row.rate_to_sar, row.source = rate, source
    else:
        session.add(p.FxRate(date=on, ccy=ccy, kind=kind, rate_to_sar=rate, source=source))
    session.flush()


def convert(session, amount, from_ccy, to_ccy, on: date, kind="SPOT") -> Decimal:
    return q2(D(str(amount)) * D(str(cross_rate(session, from_ccy, to_ccy, on, kind))))


# ---- posting ---------------------------------------------------------------------------------
def _entity(session, code):
    e = session.execute(select(p.Entity).where(p.Entity.code == code)).scalars().first()
    if not e:
        raise P2Error(f"Unknown entity {code}")
    return e


def _next_ref(session, prefix):
    n = session.execute(select(p.GJournal.id).order_by(p.GJournal.id.desc())).scalars().first() or 0
    return f"{prefix}-{n + 1:06d}"


def gpost(session: Session, entity: str, on: date, description: str, lines: list, *, currency: str = None,
          rate: float = None, source: str = "MANUAL", ic_ref: str = None, ic_partner: str = None,
          user: str = "system", branch: str = None):
    """Post a balanced journal into the group ledger.

    lines carry debit/credit in the TRANSACTION currency; they are converted to the entity's functional
    currency at `rate` (default: spot on the posting date). Rounding residue (<= 0.05) is absorbed in the
    largest line so the functional-currency entry balances to the cent.
    """
    ent = _entity(session, entity) if isinstance(entity, str) else entity
    currency = currency or ent.functional_ccy
    if currency not in p.CURRENCIES:
        raise P2Error(f"Unsupported currency {currency}")
    if rate is None:
        rate = cross_rate(session, currency, ent.functional_ccy, on)
    locked = session.execute(select(p.PeriodLock).where(p.PeriodLock.entity_id == ent.id,
                             p.PeriodLock.year == on.year, p.PeriodLock.month == on.month)).scalars().first()
    if locked:
        raise P2Error(f"Period {on.year}-{on.month:02d} is locked for {ent.code}.")
    fc_d = sum((q2(l.get("debit", 0) or 0) for l in lines), ZERO)
    fc_c = sum((q2(l.get("credit", 0) or 0) for l in lines), ZERO)
    if fc_d != fc_c:
        raise P2Error(f"Entry is not balanced in {currency}: {fc_d} <> {fc_c}")
    if len(lines) < 2:
        raise P2Error("A journal needs at least two lines.")
    conv = []
    for l in lines:
        acct_info(session, l["account"])
        d, c = q2(l.get("debit", 0) or 0), q2(l.get("credit", 0) or 0)
        conv.append([l, q2(d * D(str(rate))), q2(c * D(str(rate))), d - c])
    diff = sum(x[1] for x in conv) - sum(x[2] for x in conv)
    if diff != ZERO:
        if abs(diff) > D("0.05"):
            raise P2Error(f"Rounding difference too large: {diff}")
        big = max(conv, key=lambda x: x[1] + x[2])
        if big[1] > 0:
            big[1] -= diff
        else:
            big[2] += diff
    partner = _entity(session, ic_partner) if ic_partner else None
    br = None
    if branch:
        br = session.execute(select(p.Branch).where(p.Branch.code == branch)).scalars().first()
    j = p.GJournal(entity_id=ent.id, branch_id=br.id if br else None, ref=_next_ref(session, "GJ"), date=on,
                   description=description, source=source, ic_ref=ic_ref,
                   ic_partner_id=partner.id if partner else None, currency=currency, rate=rate, created_by=user)
    session.add(j)
    session.flush()
    for l, d, c, fc in conv:
        session.add(p.GLine(journal_id=j.id, account=l["account"], debit=d, credit=c, fc_amount=fc,
                            memo=l.get("memo")))
    session.flush()
    return j


def lock_entity_period(session, entity: str, year: int, month: int, user: str):
    ent = _entity(session, entity)
    if not session.execute(select(p.PeriodLock).where(p.PeriodLock.entity_id == ent.id, p.PeriodLock.year == year,
                                                      p.PeriodLock.month == month)).scalars().first():
        session.add(p.PeriodLock(entity_id=ent.id, year=year, month=month, locked_by=user))
        session.flush()


# ---- foreign currency transactions -------------------------------------------------------------
def fx_invoice(session, entity: str, kind: str, ccy: str, fc_net, on: date, p_and_l_account: str,
               ref: str, user="system"):
    """Foreign-currency AR (sales) or AP (purchase) invoice, recorded at the spot rate on the transaction
    date (IAS 21.21) and tracked as a monetary item."""
    ent = _entity(session, entity)
    rate = cross_rate(session, ccy, ent.functional_ccy, on)
    ctrl = "1201" if kind == "AR" else "2101"
    if kind == "AR":
        lines = [{"account": ctrl, "debit": fc_net}, {"account": p_and_l_account, "credit": fc_net}]
    else:
        lines = [{"account": p_and_l_account, "debit": fc_net}, {"account": ctrl, "credit": fc_net}]
    j = gpost(session, entity, on, f"{kind} invoice {ref} ({ccy})", lines, currency=ccy, rate=rate,
              source="FX_" + kind, user=user)
    session.add(p.FxOpenItem(entity_id=ent.id, kind=kind, ref=ref, ccy=ccy, fc_amount=q2(fc_net),
                             carrying_rate=rate, date=on, control_account=ctrl))
    session.flush()
    return j


def fx_settle(session, entity: str, ref: str, fc_amount, on: date, bank_account: str = "1102", user="system"):
    """Settle (part of) an open item at the spot rate; the difference to the carrying amount is a REALIZED
    FX gain or loss (7105 / 8105)."""
    ent = _entity(session, entity)
    it = session.execute(select(p.FxOpenItem).where(p.FxOpenItem.ref == ref,
                                                    p.FxOpenItem.entity_id == ent.id)).scalars().first()
    if not it or it.settled:
        raise P2Error(f"Open item {ref} not found or already settled")
    fc = q2(fc_amount)
    if fc <= 0 or fc > it.fc_amount:
        raise P2Error("Settlement exceeds the outstanding amount")
    spot = cross_rate(session, it.ccy, ent.functional_ccy, on)
    carry_fn = q2(fc * D(str(it.carrying_rate)))
    cash_fn = q2(fc * D(str(spot)))
    diff = cash_fn - carry_fn  # AR: positive => gain
    if it.kind in ("AR", "BANK"):
        lines = [{"account": bank_account, "debit": cash_fn}, {"account": it.control_account, "credit": carry_fn}]
        if diff > 0:
            lines.append({"account": "7105", "credit": diff})
        elif diff < 0:
            lines.append({"account": "8105", "debit": -diff})
    else:  # AP / LOAN: paying more cash than carried is a loss
        lines = [{"account": it.control_account, "debit": carry_fn}, {"account": bank_account, "credit": cash_fn}]
        if diff > 0:
            lines.append({"account": "8105", "debit": diff})
        elif diff < 0:
            lines.append({"account": "7105", "credit": -diff})
    j = gpost(session, entity, on, f"Settlement of {ref} ({fc} {it.ccy} at {spot:.6f})", lines,
              currency=ent.functional_ccy, rate=1.0, source="FX_SETTLE", user=user)
    it.fc_amount = it.fc_amount - fc
    if it.fc_amount == 0:
        it.settled = True
    session.flush()
    realized = diff if it.kind in ("AR", "BANK") else -diff
    return j, realized


def revalue(session, entity: str, on: date, user="system"):
    """Period-end revaluation of open foreign monetary items at the closing rate (IAS 21.23(a)).
    Differences are UNREALIZED FX gains/losses in profit or loss (7191 / 8191)."""
    ent = _entity(session, entity)
    items = session.execute(select(p.FxOpenItem).where(p.FxOpenItem.entity_id == ent.id,
                                                       p.FxOpenItem.settled == False)).scalars().all()
    lines, detail, net = [], [], ZERO
    for it in items:
        close = cross_rate(session, it.ccy, ent.functional_ccy, on)
        old = q2(it.fc_amount * D(str(it.carrying_rate)))
        new = q2(it.fc_amount * D(str(close)))
        adj = new - old
        if adj == 0:
            continue
        sign = 1 if it.kind in ("AR", "BANK") else -1
        gain = adj * sign
        # asset up / liability down -> gain
        if it.kind in ("AR", "BANK"):
            lines.append({"account": it.control_account, "debit": adj} if adj > 0 else
                         {"account": it.control_account, "credit": -adj})
        else:
            lines.append({"account": it.control_account, "credit": adj} if adj > 0 else
                         {"account": it.control_account, "debit": -adj})
        net += gain
        detail.append((it.ref, it.ccy, it.fc_amount, it.carrying_rate, close, gain))
        it.carrying_rate = close
    if not lines:
        return None, [], ZERO
    if net > 0:
        lines.append({"account": "7191", "credit": net})
    elif net < 0:
        lines.append({"account": "8191", "debit": -net})
    j = gpost(session, entity, on, f"FX revaluation at closing rate {on}", lines, currency=ent.functional_ccy,
              rate=1.0, source="FX_REVAL", user=user)
    return j, detail, net


# ---- translation (IAS 21.39) ---------------------------------------------------------------------------
def translate_tb(session, entity: p.Entity, tb: dict, as_of: date, year: int):
    """Translate a functional-currency trial balance {account: Dr-Cr} to SAR.

    Assets/liabilities at the closing rate, income and expenses at the average rate, equity at the
    historical rate. The balancing difference is the foreign currency translation reserve in OCI (3191).
    Returns (translated {account: Dr-Cr SAR}, cta_amount_SAR (credit-positive), rates dict).
    """
    if entity.functional_ccy == REPORTING_CCY:
        return dict(tb), ZERO, {"closing": 1.0, "average": 1.0, "historical": 1.0}
    closing = get_rate(session, entity.functional_ccy, as_of)
    try:
        average = get_rate(session, entity.functional_ccy, date(year, 12, 31), "AVERAGE")
    except P2Error:
        average = closing
    hist = entity.hist_rate or closing
    out, total = {}, ZERO
    for code, bal in tb.items():
        typ = acct_info(session, code)[2]
        r = average if typ in PL_TYPES else (hist if typ == "EQUITY" else closing)
        out[code] = q2(D(bal) * D(str(r)))
        total += out[code]
    cta = total  # credit-positive amount of the reserve line that balances the translated TB
    if total != 0:
        out["3191"] = out.get("3191", ZERO) - total
    return out, cta, {"closing": closing, "average": average, "historical": hist}
