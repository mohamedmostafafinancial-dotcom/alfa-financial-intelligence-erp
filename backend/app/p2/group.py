"""Multi-company ERP: entity ledgers, intercompany reconciliation, translation, eliminations and the
consolidated trial balance / statements (IFRS 10 mechanics, simplified and documented).

Entity ledgers:
  * ALFA (parent): Phase 1 ledger (journal_entries) plus Phase 2 group-ledger journals for that entity.
  * Subsidiaries: group-ledger journals (p2_journals / p2_lines), each in its functional currency.
"""
from collections import defaultdict
from datetime import date

from sqlalchemy import func, select, type_coerce
from sqlalchemy.orm import Session

from .. import models as m
from ..db import Money
m.Money = Money
from ..ledger import balances_by_account
from . import models as p
from .core import D, ZERO, PL_TYPES, acct_info, q2
from .fx import REPORTING_CCY, translate_tb, P2Error

PARENT = "ALFA"
FULL_GROUP_ROLES = ["SYSTEM_ADMIN", "FINANCE_MANAGER", "EXECUTIVE", "INTERNAL_AUDITOR", "CHIEF_ACCOUNTANT"]


def entities(session) -> list:
    return session.execute(select(p.Entity).where(p.Entity.active == True).order_by(p.Entity.id)).scalars().all()


def allowed_entities(session, username: str, role: str, need: str = "READ") -> list:
    """Entity-level permissions: group-wide roles see all entities; others only their assigned ones."""
    ents = entities(session)
    if role in FULL_GROUP_ROLES and not (need != "READ" and role in ("EXECUTIVE", "INTERNAL_AUDITOR")):
        return ents
    rank = {"READ": 1, "POST": 2, "ADMIN": 3}
    acc = {a.entity_code: a.level for a in session.execute(
        select(p.UserEntityAccess).where(p.UserEntityAccess.username == username)).scalars()}
    return [e for e in ents if e.code in acc and rank[acc[e.code]] >= rank[need]]


def entity_tb(session, ent: p.Entity, upto: date, year: int) -> dict:
    """{account: Dr-Cr} in the entity's functional currency.
    P&L accounts cover the fiscal `year` only; balance-sheet accounts are cumulative."""
    tb = defaultdict(lambda: ZERO)
    jan1 = date(year, 1, 1)
    if ent.code == PARENT:
        for code, (_, _, typ, _, bal) in balances_by_account(session, upto=upto).items():
            if typ not in PL_TYPES:
                tb[code] += bal
        for code, (_, _, typ, _, bal) in balances_by_account(session, upto=upto, since=jan1).items():
            if typ in PL_TYPES:
                tb[code] += bal
    q = (select(p.GLine.account, func.sum(p.GLine.debit - p.GLine.credit))
         .select_from(p.GLine).join(p.GJournal, p.GJournal.id == p.GLine.journal_id)
         .where(p.GJournal.entity_id == ent.id, p.GJournal.date <= upto).group_by(p.GLine.account))
    jq = (select(p.GLine.account, p.GJournal.date, p.GLine.debit, p.GLine.credit)
          .join(p.GJournal, p.GJournal.id == p.GLine.journal_id)
          .where(p.GJournal.entity_id == ent.id, p.GJournal.date <= upto))
    for acc, dt, d, c in session.execute(jq):
        typ = acct_info(session, acc)[2]
        if typ in PL_TYPES and dt < jan1:
            continue
        tb[acc] += D(d) - D(c)
    return {k: v for k, v in tb.items() if v != ZERO}


def ic_reconciliation(session, upto: date):
    """Match both sides of each intercompany transaction in the TRANSACTION currency."""
    names = {e.id: e.code for e in entities(session)}
    rows = session.execute(select(p.GJournal, p.GLine).join(p.GLine, p.GLine.journal_id == p.GJournal.id)
                           .where(p.GJournal.ic_ref != None, p.GJournal.date <= upto,
                                  p.GLine.account.in_(["1290", "2190"]))).all()
    by = defaultdict(lambda: {"recv": None, "pay": None})
    for j, ln in rows:
        rec = by[j.ic_ref]
        fc = D(ln.fc_amount or 0)
        if ln.account == "1290":
            rec["recv"] = (names[j.entity_id], names[j.ic_partner_id], j.currency, rec["recv"][3] + fc if rec["recv"] else fc)
        else:
            rec["pay"] = (names[j.entity_id], names[j.ic_partner_id], j.currency, rec["pay"][3] - fc if rec["pay"] else -fc)
    out = []
    for ref, rec in sorted(by.items()):
        r, y = rec["recv"], rec["pay"]
        if r and y:
            diff = r[3] - y[3]
            status = "MATCHED" if diff == 0 else "DIFFERENCE"
        else:
            diff = (r[3] if r else ZERO) - (y[3] if y else ZERO)
            status = "ONE_SIDED"
        out.append(dict(ic_ref=ref, creditor=(r or y)[0] if r else (y[1]), debtor=(y or r)[0] if y else (r[1]),
                        currency=(r or y)[2], receivable=r[3] if r else ZERO, payable=y[3] if y else ZERO,
                        difference=diff, status=status))
    return out


def consolidate(session: Session, upto: date = date(2025, 12, 31)):
    """Full consolidation. Returns dict with per-entity translated TBs, eliminations, consolidated TB,
    income statement, balance sheet and checks."""
    year = upto.year
    ents = entities(session)
    per, cta_by, rates = {}, {}, {}
    for e in ents:
        tb = entity_tb(session, e, upto, year)
        tr, cta, rt = translate_tb(session, e, tb, upto, year)
        per[e.code] = (tb, tr)
        cta_by[e.code], rates[e.code] = cta, rt
    combined = defaultdict(lambda: ZERO)
    for code, (_, tr) in per.items():
        for acc, bal in tr.items():
            combined[acc] += bal
    elim = []  # (account, Dr-Cr, reason)

    def add(reason, acc, amt):
        if amt != ZERO:
            elim.append((acc, q2(amt), reason))

    # 1. intercompany balances
    ic_r, ic_p = combined.get("1290", ZERO), combined.get("2190", ZERO)
    add("Eliminate intercompany receivables", "1290", -ic_r)
    add("Eliminate intercompany payables", "2190", -ic_p)
    add("IC balance difference (unmatched, to suspense)", "9990", ic_r + ic_p)
    # 2. intercompany income / expense. Goods sales are eliminated against cost of sales (the buyer holds the
    #    goods in inventory or has sold them on); services against the buyer's intercompany expense.
    goods = ZERO
    jq = (select(p.GJournal.entity_id, type_coerce(p.GLine.credit - p.GLine.debit, m.Money))
          .join(p.GLine, p.GLine.journal_id == p.GJournal.id)
          .where(p.GJournal.source == "IC_GOODS", p.GLine.account == "4990", p.GJournal.date <= upto))
    by_id = {e.id: e for e in ents}
    for eid, amt in session.execute(jq):
        goods += q2(D(amt) * D(str(rates[by_id[eid].code]["average"])))
    ic_rev, ic_exp = combined.get("4990", ZERO), combined.get("6990", ZERO)
    add("Eliminate intercompany revenue", "4990", -ic_rev)
    add("Eliminate intercompany goods sales against cost of sales", "5101", -goods)
    add("Eliminate intercompany expense", "6990", -ic_exp)
    add("IC services difference (unmatched, to suspense)", "9990", goods + ic_exp + ic_rev)
    # 3. unrealised profit in group inventory
    up = session.execute(select(p.ModelAssumption).where(p.ModelAssumption.model == "consolidation",
                         p.ModelAssumption.key == "ic_inventory_unrealised_profit")).scalars().first()
    if up and up.value:
        add("Unrealised intercompany profit in inventory (IFRS 10.B86)", "5101", D(str(up.value)))
        add("Unrealised intercompany profit in inventory (IFRS 10.B86)", "1304", -D(str(up.value)))
    # 4. investment vs equity of subsidiaries; NCI
    nci_info = {}
    for e in ents:
        if e.is_parent:
            continue
        cap = -per[e.code][1].get("3101", ZERO)           # credit-positive translated share capital
        inv = q2(cap * D(str(e.ownership_pct)) / D("100"))
        add(f"Eliminate investment in {e.code} against share capital", "3101", cap)
        add(f"Eliminate investment in {e.code}", "1710", -inv)
        add(f"NCI share of {e.code} capital", "3190", -(cap - inv))
        nci_pct = D("1") - D(str(e.ownership_pct)) / D("100")
        profit = -sum((b for a, b in per[e.code][1].items() if acct_info(session, a)[2] in PL_TYPES), ZERO)
        nci_info[e.code] = dict(pct=nci_pct, profit=q2(profit * nci_pct), cta=q2(cta_by[e.code] * nci_pct),
                                capital=q2(cap - inv))
    cons = defaultdict(lambda: ZERO)
    for a, b in combined.items():
        cons[a] += b
    for a, b, _ in elim:
        cons[a] += b
    cons = {k: v for k, v in cons.items() if v != ZERO}
    # statements
    sec = defaultdict(lambda: ZERO)
    detail = defaultdict(list)
    for acc, bal in sorted(cons.items()):
        en, ar, typ, sub = acct_info(session, acc)
        sec[typ] += bal
        detail[typ].append((acc, en, ar, bal))
    net_profit = -sum((sec[t] for t in PL_TYPES), ZERO)
    nci_profit = sum((v["profit"] for v in nci_info.values()), ZERO)
    nci_cta = sum((v["cta"] for v in nci_info.values()), ZERO)
    nci_total = -cons.get("3190", ZERO) + nci_profit + nci_cta
    equity_accounts = -sec["EQUITY"]
    total_equity = equity_accounts + net_profit
    assets, liabilities = sec["ASSET"], -sec["LIABILITY"]
    return dict(year=year, upto=upto, per_entity={k: v for k, v in per.items()}, rates=rates, cta=cta_by,
                combined=dict(combined), eliminations=elim, consolidated=cons, sections=dict(sec),
                detail=detail, net_profit=q2(net_profit), nci_profit=q2(nci_profit), nci_total=q2(nci_total),
                owners_profit=q2(net_profit - nci_profit), total_assets=q2(assets), total_liabilities=q2(liabilities),
                total_equity=q2(total_equity), nci_info=nci_info,
                tb_balanced=sum(cons.values(), ZERO) == ZERO,
                bs_balanced=q2(assets) == q2(liabilities + total_equity),
                elim_balanced=sum((b for _, b, _ in elim), ZERO) == ZERO)
