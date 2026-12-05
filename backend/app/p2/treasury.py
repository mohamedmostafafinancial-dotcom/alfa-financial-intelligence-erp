"""Advanced treasury: daily liquidity, facilities and utilisation, debt maturity, covenants, stress tests, alerts."""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select, type_coerce

from .. import models as m
from ..db import Money
from ..forecast import thirteen_week_forecast, MIN_CASH_POLICY
from ..ledger import balance, balances_by_account
from . import models as p
from .core import D, ZERO, q2
from .modeling import actuals

m.Money = Money
CASH = ("1101", "1102", "1103", "1104", "1105", "1106", "1107")


def daily_liquidity(session, start=date(2025, 12, 1), end=date(2025, 12, 31)):
    """Daily closing cash per day from posted GL lines."""
    opening = sum((balance(session, c, upto=start - timedelta(days=1)) for c in CASH), ZERO)
    rows = session.execute(select(m.JournalEntry.date, type_coerce(func.sum(m.JournalLine.debit - m.JournalLine.credit), Money))
                           .join(m.JournalLine, m.JournalLine.entry_id == m.JournalEntry.id)
                           .join(m.Account, m.Account.id == m.JournalLine.account_id)
                           .where(m.JournalEntry.status == "POSTED", m.Account.code.in_(CASH),
                                  m.JournalEntry.date >= start, m.JournalEntry.date <= end)
                           .group_by(m.JournalEntry.date)).all()
    mv = {d: D(v) for d, v in rows}
    out, bal, d = [], opening, start
    while d <= end:
        change = mv.get(d, ZERO)
        bal += change
        out.append(dict(date=d, net_movement=change, closing=bal))
        d += timedelta(days=1)
    return dict(rows=out, opening=opening, min=min(r["closing"] for r in out), max=max(r["closing"] for r in out),
                closing=out[-1]["closing"])


def facilities(session, today=date(2025, 12, 31)):
    rows, lim, drawn = [], ZERO, ZERO
    for f in session.execute(select(p.BankFacility).order_by(p.BankFacility.bank)).scalars():
        util = float(D(f.drawn) / D(f.limit)) if D(f.limit) else 0.0
        rows.append(dict(bank=f.bank, kind=f.kind, limit=D(f.limit), drawn=D(f.drawn), available=D(f.limit) - D(f.drawn),
                         utilisation=util, rate_pct=f.rate_pct, maturity=f.maturity, days_to_maturity=(f.maturity - today).days))
        lim += D(f.limit); drawn += D(f.drawn)
    return dict(rows=rows, total_limit=lim, total_drawn=drawn, utilisation=float(drawn / lim) if lim else 0.0,
                headroom=lim - drawn)


def debt_maturity(session, today=date(2025, 12, 31)):
    buckets = defaultdict(lambda: ZERO)
    for f in session.execute(select(p.BankFacility)).scalars():
        if f.kind == "LG" or D(f.drawn) == 0:
            continue
        years = max(1, f.maturity.year - today.year)
        if f.amortizing and years > 1:
            part = D(f.drawn) / years
            for y in range(today.year + 1, f.maturity.year + 1):
                buckets[y] += part
        else:
            buckets[f.maturity.year] += D(f.drawn)
    rows = [dict(year=y, amount=q2(a)) for y, a in sorted(buckets.items())]
    total = sum((r["amount"] for r in rows), ZERO)
    cum = ZERO
    for r in rows:
        cum += r["amount"]
        r["pct_of_total"] = float(r["amount"] / total) if total else 0.0
        r["cumulative_pct"] = float(cum / total) if total else 0.0
    return dict(rows=rows, total=total)


def metrics(session, year=2025):
    ac = actuals(session, year)
    bs = ac["bs"]
    ebitda = float(ac["ebitda"])
    debt, cash = float(bs["debt"]), float(bs["cash"])
    cur_assets = cash + float(bs["ar"]) + float(bs["inv"]) + float(bs["oca"])
    # v2.2.0: the current portion of debt comes from facility maturities (drawn amounts falling due within 12 months
    # of the balance sheet date). v2.1.0 treated a flat 20% of debt as current. The flat rule is only a labelled
    # fallback when no facility schedule exists.
    from datetime import date as _date
    fac = session.execute(select(p.BankFacility).where(p.BankFacility.kind != "LG")).scalars().all()
    if fac:
        cur_debt = sum(float(D(f.drawn)) for f in fac if f.maturity <= _date(year + 1, 12, 31))
        basis = "facility maturities within 12 months"
    else:
        cur_debt, basis = 0.2 * debt, "FALLBACK ASSUMPTION: 20% of debt (no facility schedule)"
    cur_liab = float(bs["ap"] + bs["ol"]) + min(cur_debt, debt)
    return dict(NET_DEBT_EBITDA=(debt - cash) / ebitda if ebitda else None,
                CURRENT_RATIO=cur_assets / cur_liab if cur_liab else None,
                GEARING=debt / (debt + float(ac["equity"])), EBITDA=ebitda, DEBT=debt, CASH=cash, CURRENT_DEBT=cur_debt, CURRENT_DEBT_BASIS=basis,
                INTEREST_COVER=(ebitda - float(ac["dep"])) / float(ac["finance"]) if ac["finance"] else None)


def covenants(session, year=2025):
    mt = metrics(session, year)
    fac = session.execute(select(p.BankFacility).where(p.BankFacility.kind != "LG")).scalars().all()
    service = sum(float(D(f.drawn)) / max(1, (f.maturity.year - year)) + float(D(f.drawn)) * f.rate_pct / 100 for f in fac)
    # DSCR uses cash flow available for debt service ~ 70% of EBITDA. This is an ASSUMPTION (documented), not a measured figure.
    mt["DSCR"] = mt["EBITDA"] * 0.7 / service if service else None
    mt["DSCR_BASIS"] = "ASSUMPTION: CFADS = 70% of EBITDA"
    rows = []
    for c in session.execute(select(p.Covenant).order_by(p.Covenant.bank, p.Covenant.metric)).scalars():
        val = mt.get(c.metric)
        if val is None:
            status, headroom = "N/A", None
        else:
            headroom = (c.threshold - val) / c.threshold if c.op == "<=" else (val - c.threshold) / c.threshold
            status = "BREACH" if headroom < 0 else ("WARNING" if headroom < 0.10 else "OK")
        rows.append(dict(bank=c.bank, metric=c.metric, op=c.op, threshold=c.threshold, actual=val, headroom=headroom, status=status))
    return dict(rows=rows, metrics=mt)


def stress_test(session, delay_weeks=2, collections_haircut=0.10, payments_increase=0.05, revenue_drop=0.0):
    base = thirteen_week_forecast(session)
    weeks = base["weeks"]
    rec = [D(w["receipts"]) for w in weeks]
    pay = [D(w["payments"]) for w in weeks]
    st_rec = [ZERO] * 13
    for i, r in enumerate(rec):
        j = i + delay_weeks
        if j < 13:
            st_rec[j] += r * (D("1") - D(str(collections_haircut)) - D(str(revenue_drop)))
    st_pay = [x * (D("1") + D(str(payments_increase))) for x in pay]
    bal = D(base["opening_cash"])
    rows, minb, minw = [], bal, 0
    for i in range(13):
        bal = bal + st_rec[i] - st_pay[i]
        if bal < minb:
            minb, minw = bal, i + 1
        rows.append(dict(week=i + 1, base_closing=D(weeks[i]["closing"]), stress_receipts=st_rec[i], stress_payments=st_pay[i], stress_closing=bal))
    return dict(rows=rows, base_min=D(base["min_balance"]), stress_min=minb, stress_min_week=minw, policy_floor=MIN_CASH_POLICY,
                shortfall_vs_policy=max(ZERO, MIN_CASH_POLICY - minb), delay_weeks=delay_weeks,
                collections_haircut=collections_haircut, payments_increase=payments_increase, revenue_drop=revenue_drop,
                breach=minb < MIN_CASH_POLICY)


def alerts(session, today=date(2025, 12, 31)):
    out = []
    base = thirteen_week_forecast(session)
    for w in base["warnings"]:
        out.append(dict(level=w["level"].upper(), area="13-week forecast", message_en=w["message_en"], message_ar=w["message_ar"]))
    for r in facilities(session)["rows"]:
        if r["utilisation"] >= 0.80:
            out.append(dict(level="WARNING", area="Facilities", message_en=f"{r['bank']} {r['kind']} utilisation {r['utilisation']:.0%}.",
                            message_ar=f"استخدام تسهيل {r['bank']} بلغ {r['utilisation']:.0%}."))
        if 0 <= r["days_to_maturity"] <= 365 and r["drawn"] > 0:
            out.append(dict(level="WARNING", area="Maturity", message_en=f"{r['bank']} {r['kind']} matures in {r['days_to_maturity']} days.",
                            message_ar=f"يستحق تسهيل {r['bank']} خلال {r['days_to_maturity']} يوماً."))
    for c in covenants(session)["rows"]:
        if c["status"] in ("BREACH", "WARNING"):
            out.append(dict(level="CRITICAL" if c["status"] == "BREACH" else "WARNING", area="Covenants",
                            message_en=f"{c['bank']} covenant {c['metric']} {c['op']} {c['threshold']}: actual {c['actual']:.2f} ({c['status']}).",
                            message_ar=f"التعهد {c['metric']} لدى {c['bank']}: الفعلي {c['actual']:.2f} ({c['status']})."))
    st = stress_test(session)
    if st["breach"]:
        out.append(dict(level="WARNING", area="Stress test", message_en=f"Stress case minimum cash {st['stress_min']:,.0f} is below the policy floor {st['policy_floor']:,.0f} (week {st['stress_min_week']}).",
                        message_ar=f"أدنى نقدية في سيناريو الضغط {st['stress_min']:,.0f} أقل من الحد الأدنى."))
    return out
