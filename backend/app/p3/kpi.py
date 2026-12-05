"""Module F: CFO decision intelligence. Every KPI carries its methodology text. Figures are taken
from the ledger (posted entries only); nothing is hard-coded."""
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from .. import kpis as k1
from .. import models as m

D = Decimal
F = float


def figures(session, year):
    y = year
    rev, dcost, opex, dep = (k1._pl(session, p, y) for p in ("41", "51", "61", "69"))
    fin, zak = k1._pl(session, "81", y), k1._pl(session, "91", y)
    gross = rev + dcost
    ebitda = gross + opex
    ebit = ebitda + dep
    net = ebit + fin + zak
    cash = sum(k1._bs(session, c, y) for c in ("1101", "1102", "1103", "1104"))
    ar, inv = k1._bs(session, "1201", y), k1._bs(session, "13", y)
    prepaid = k1._bs(session, "140", y) - k1._bs(session, "1404", y)
    ca = cash + ar + inv + prepaid
    ppe = k1._bs(session, "150", y) - k1._bs(session, "155", y, "c")
    ta = ca + ppe
    ap = k1._bs(session, "2101", y, "c")
    cl = sum(k1._bs(session, p, y, "c") for p in ("21", "23")) + (k1._bs(session, "2201", y, "c") - k1._bs(session, "1404", y))
    loans = k1._bs(session, "24", y, "c")
    eq = k1._bs(session, "3", y, "c") + net
    f = lambda x: float(x)
    return dict(revenue=f(rev), direct_costs=f(-dcost), gross_profit=f(gross), opex=f(-opex), ebitda=f(ebitda), depreciation=f(-dep),
                ebit=f(ebit), finance_cost=f(-fin), zakat_tax=f(-zak), net_profit=f(net), cash=f(cash), receivables=f(ar),
                inventory=f(inv), prepaid=f(prepaid), current_assets=f(ca), total_assets=f(ta), payables=f(ap),
                current_liabilities=f(cl), debt=f(loans), equity=f(eq))


METHODOLOGY = {
    "gross_margin_pct": "(Revenue - direct costs) / Revenue x 100. Source: accounts 41xx and 51xx.",
    "ebitda_margin_pct": "EBITDA / Revenue x 100. EBITDA = gross profit - operating expenses excluding depreciation (61xx).",
    "ebit_margin_pct": "EBIT / Revenue x 100. EBIT = EBITDA - depreciation (69xx).",
    "net_margin_pct": "Net profit / Revenue x 100. Net profit after finance costs (81xx) and zakat/tax (91xx).",
    "roa_pct": "Net profit / closing total assets x 100 (closing balance, not average).",
    "roe_pct": "Net profit / closing equity x 100 (closing balance, not average).",
    "roic_pct": "NOPAT / invested capital x 100. NOPAT = EBIT x (1 - tax_rate); invested capital = equity + debt - cash. tax_rate is an input (default: zakat/tax charge divided by pre-tax profit).",
    "current_ratio": "Current assets / current liabilities.",
    "quick_ratio": "(Current assets - inventory - prepaid) / current liabilities.",
    "cash_ratio": "Cash and bank / current liabilities.",
    "operating_cash_flow": "Indirect proxy: net profit + depreciation - increase in (receivables + inventory) + increase in payables, using the prior year balance from the ledger when available. Label: derived, not a cash flow statement.",
    "dso": "Receivables / Revenue x 365.", "dio": "Inventory / direct costs x 365.", "dpo": "Payables / direct costs x 365.",
    "asset_turnover": "Revenue / closing total assets.", "ccc": "DSO + DIO - DPO.",
    "debt_to_equity": "Debt / equity.", "debt_to_ebitda": "Debt / EBITDA.", "interest_coverage": "EBIT / finance costs.",
    "net_debt": "Debt - cash and bank.",
    "cash_burn_monthly": "Max(0, -(operating cash flow) / 12). Zero when operating cash flow is positive.",
    "liquidity_gap": "Max(0, current liabilities - (cash + receivables)). Cash plus receivables available to meet current liabilities.",
}
DRILL = {"revenue": "41", "direct_costs": "51", "opex": "61", "cash": "110", "receivables": "1201", "inventory": "13", "payables": "2101", "debt": "24"}


def _div(a, b):
    return a / b if b else None


def extended(f: dict, tax_rate=None, prior: dict = None):
    pbt = f["ebit"] - f["finance_cost"]
    tr = tax_rate if tax_rate is not None else (_div(f["zakat_tax"], pbt) or 0.0)
    nopat = f["ebit"] * (1 - tr)
    ic = f["equity"] + f["debt"] - f["cash"]
    ocf = f["net_profit"] + f["depreciation"]
    if prior:
        ocf += -(f["receivables"] - prior["receivables"]) - (f["inventory"] - prior["inventory"]) + (f["payables"] - prior["payables"])
    pct = lambda a, b: (a / b * 100) if b else None
    dso = _div(f["receivables"], f["revenue"]); dso = dso * 365 if dso is not None else None
    dio = _div(f["inventory"], f["direct_costs"]); dio = dio * 365 if dio is not None else None
    dpo = _div(f["payables"], f["direct_costs"]); dpo = dpo * 365 if dpo is not None else None
    ccc = (dso or 0) + (dio or 0) - (dpo or 0) if None not in (dso, dio, dpo) else None
    out = dict(
        gross_margin_pct=pct(f["gross_profit"], f["revenue"]), ebitda_margin_pct=pct(f["ebitda"], f["revenue"]),
        ebit_margin_pct=pct(f["ebit"], f["revenue"]), net_margin_pct=pct(f["net_profit"], f["revenue"]),
        roa_pct=pct(f["net_profit"], f["total_assets"]), roe_pct=pct(f["net_profit"], f["equity"]), roic_pct=pct(nopat, ic),
        current_ratio=_div(f["current_assets"], f["current_liabilities"]),
        quick_ratio=_div(f["current_assets"] - f["inventory"] - f["prepaid"], f["current_liabilities"]),
        cash_ratio=_div(f["cash"], f["current_liabilities"]), operating_cash_flow=ocf,
        dso=dso, dio=dio, dpo=dpo, asset_turnover=_div(f["revenue"], f["total_assets"]), ccc=ccc,
        debt_to_equity=_div(f["debt"], f["equity"]), debt_to_ebitda=_div(f["debt"], f["ebitda"]),
        interest_coverage=_div(f["ebit"], f["finance_cost"]), net_debt=f["debt"] - f["cash"],
        cash_burn_monthly=max(0.0, -ocf / 12), liquidity_gap=max(0.0, f["current_liabilities"] - (f["cash"] + f["receivables"])))
    return {k: dict(value=v, methodology=METHODOLOGY[k]) for k, v in out.items()}


def trend(series: list):
    """series: [(period, value)] -> direction and change over the window (simple endpoints, plus slope by least squares)."""
    pts = [(i, v) for i, (_, v) in enumerate(series) if v is not None]
    if len(pts) < 2:
        return dict(direction="insufficient data")
    n = len(pts); sx = sum(i for i, _ in pts); sy = sum(v for _, v in pts)
    sxx = sum(i * i for i, _ in pts); sxy = sum(i * v for i, v in pts)
    slope = (n * sxy - sx * sy) / (n * sxx - sx * sx)
    first, last = pts[0][1], pts[-1][1]
    return dict(direction="up" if slope > 0 else "down" if slope < 0 else "flat", slope=slope, change=last - first,
                change_pct=((last - first) / abs(first) * 100) if first else None)


# Thresholds are policy parameters (editable), not regulatory values.
DEFAULT_THRESHOLDS = {
    "current_ratio": (1.0, 1.5, True), "quick_ratio": (0.8, 1.0, True), "net_margin_pct": (0, 8, True),
    "interest_coverage": (1.5, 3.0, True), "debt_to_equity": (2.0, 1.0, False), "ccc": (120, 60, False),
}


def health_score(kp: dict, thresholds=None, weights=None):
    """0-100 score: each KPI scores 0 (at/over the 'poor' limit), 100 (at/over the 'good' limit), linear in between;
    missing KPIs are excluded and the weight redistributed. Returns score, band and per-KPI detail."""
    th = thresholds or DEFAULT_THRESHOLDS
    w = weights or {k: 1.0 for k in th}
    tot, wsum, detail = 0.0, 0.0, {}
    for key, (poor, good, higher) in th.items():
        v = kp.get(key, {}).get("value")
        if v is None:
            continue
        s = (v - poor) / (good - poor)
        s = max(0.0, min(1.0, s)) * 100
        detail[key] = round(s, 1)
        tot += s * w.get(key, 1.0); wsum += w.get(key, 1.0)
    score = tot / wsum if wsum else None
    band = None if score is None else "STRONG" if score >= 75 else "ADEQUATE" if score >= 50 else "WEAK"
    return dict(score=round(score, 1) if score is not None else None, band=band, detail=detail)


def alerts_and_recommendations(kp: dict):
    v = lambda k: kp.get(k, {}).get("value")
    out = []
    def add(sev, msg, rec): out.append(dict(severity=sev, message=msg, recommendation=rec))
    if v("current_ratio") is not None and v("current_ratio") < 1:
        add("HIGH", "Current ratio below 1.0", "Prioritise collections and renegotiate payment terms; review short-term facilities.")
    if v("liquidity_gap") and v("liquidity_gap") > 0:
        add("HIGH", "Cash plus receivables do not cover current liabilities", "Prepare a funding plan or defer discretionary payments.")
    if v("interest_coverage") is not None and v("interest_coverage") < 2:
        add("MEDIUM", "Interest coverage below 2.0x", "Review debt structure and covenant headroom.")
    if v("debt_to_ebitda") is not None and v("debt_to_ebitda") > 3.5:
        add("MEDIUM", "Debt/EBITDA above 3.5x", "Reduce leverage or improve EBITDA before new borrowing.")
    if v("ccc") is not None and v("ccc") > 90:
        add("MEDIUM", "Cash conversion cycle above 90 days", "Tighten credit control and inventory levels.")
    if v("net_margin_pct") is not None and v("net_margin_pct") < 0:
        add("HIGH", "Net loss for the period", "Investigate cost structure and pricing by line of business.")
    return out


def drill_down(session, kpi_key, year, limit=200):
    """Source journal lines behind a base figure."""
    prefix = DRILL.get(kpi_key)
    if not prefix:
        raise ValueError("no drill-down for %s" % kpi_key)
    q = (select(m.JournalEntry.ref, m.JournalEntry.date, m.Account.code, m.JournalLine.debit, m.JournalLine.credit, m.JournalLine.description)
         .join(m.JournalEntry, m.JournalEntry.id == m.JournalLine.entry_id).join(m.Account, m.Account.id == m.JournalLine.account_id)
         .where(m.JournalEntry.status == "POSTED", m.Account.code.like(prefix + "%"), m.JournalEntry.date >= date(year, 1, 1),
                m.JournalEntry.date <= date(year, 12, 31), m.JournalEntry.entry_type != "CLOSING")
         .order_by(m.JournalEntry.date, m.JournalEntry.ref).limit(limit))
    return [dict(entry=r[0], date=str(r[1]), account=r[2], debit=float(r[3]), credit=float(r[4]), description=r[5]) for r in session.execute(q).all()]
