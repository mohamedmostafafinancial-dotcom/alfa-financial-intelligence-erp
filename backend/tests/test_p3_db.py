"""v2.1.0 database-backed tests (run on SQLite by default and on PostgreSQL with TEST_DATABASE_URL)."""
import json
from datetime import date, datetime
from decimal import Decimal as D

import pytest
from sqlalchemy import select, text

from app import models as m
from app.accounting import create_entry, post_entry, submit_entry, approve_entry, verify_audit_chain
from app.p3 import (audit, control, costing, dw, fpa, ifrs3, kpi, security3 as sec, tax, tenancy, models as t)


def _posted(session, amount, d=date(2025, 12, 20), debit="6110", credit="2110", ref=None):
    e = create_entry(session, date=d, description="p3 test", user="acct", lines=[{"account": debit, "debit": amount}, {"account": credit, "credit": amount}],
                     source="P3TEST", source_ref=ref)
    submit_entry(session, e, "acct")
    approve_entry(session, e, "chief", "CHIEF_ACCOUNTANT")
    post_entry(session, e, "chief2")
    return e


def test_migration_002_recorded_and_tables_exist(session):
    from app.p2 import migrate
    assert any(r["version"] == "002" and r["applied"] for r in migrate.status(session))
    for tb in ("p3_audit_engagements", "p3_security_events", "dw_fact_gl", "p3_tax_config"):
        session.execute(text("select count(*) from %s" % tb))


# ---- J security
def test_security_event_chain_and_tamper_detection(session):
    sec.log_event(session, "u1", "LOGIN", "user", "u1", dict(ip="127.0.0.1"))
    sec.log_event(session, "u2", "EXPORT", "report", "x")
    ok, bad, why = sec.verify_events(session)
    assert ok and bad is None
    ok2, bad2, why2 = sec.verify_events(session, hmac_key=b"another-key")
    assert not ok2 and why2 == "hmac mismatch"


def test_db_triggers_block_event_update_and_posted_journal_changes(session):
    sec.log_event(session, "u1", "X")
    with pytest.raises(Exception):
        session.execute(text("UPDATE p3_security_events SET actor='evil'"))
    session.rollback()
    e = _posted(session, 321)
    session.flush()
    with pytest.raises(Exception):
        session.execute(text("UPDATE journal_lines SET debit = 1 WHERE entry_id = :i"), {"i": e.id})
    session.rollback()
    e2 = _posted(session, 322)
    session.flush()
    with pytest.raises(Exception):
        session.execute(text("DELETE FROM journal_entries WHERE id = :i"), {"i": e2.id})
    session.rollback()


def test_maker_checker_levels_roles_and_self_approval(session):
    r = sec.request(session, "PAYMENT_RUN", "big payment", 600_000, "maker1")
    assert r.required_levels == 3
    with pytest.raises(sec.SecurityError):
        sec.decide(session, r.id, "maker1", "FINANCE_MANAGER")
    sec.decide(session, r.id, "chk1", "CHIEF_ACCOUNTANT")
    with pytest.raises(sec.SecurityError):
        sec.decide(session, r.id, "chk1", "FINANCE_MANAGER")      # same person twice
    with pytest.raises(sec.SecurityError):
        sec.decide(session, r.id, "chk2", "ACCOUNTANT")           # role not allowed
    sec.decide(session, r.id, "chk2", "FINANCE_MANAGER")
    assert r.status == "PENDING"
    sec.decide(session, r.id, "chk3", "EXECUTIVE")
    assert r.status == "APPROVED"
    assert sec.require_approved(session, r.id, "PAYMENT_RUN")
    with pytest.raises(sec.SecurityError):
        sec.require_approved(session, r.id, "OTHER")


def test_ledger_integrity_checks(session):
    assert sec.unbalanced_entries(session) == []
    assert sec.duplicate_postings(session) == []
    ok, _ = verify_audit_chain(session)
    assert ok


def test_encryption_requires_key(session, monkeypatch):
    monkeypatch.delenv("DATA_ENCRYPTION_KEY", raising=False)
    with pytest.raises(sec.SecurityError):
        sec.encrypt_value("x")
    from cryptography.fernet import Fernet
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    assert sec.decrypt_value(sec.encrypt_value("secret-iban")) == "secret-iban"


# ---- A audit workflow
def test_audit_engagement_workflow(session):
    e = audit.create_engagement(session, "ENG-T1", "Fictional Client", date(2025, 1, 1), date(2025, 12, 31), "partner",
                                benchmark="PBT", benchmark_value=2_000_000, risks=[dict(area="Revenue", inherent="high", control="medium")])
    assert e.overall_materiality == D("100000.00")
    with pytest.raises(audit.AuditError):
        audit.add_procedure(session, e.id, "Revenue", "x", "a", "a")
    p = audit.add_procedure(session, e.id, "Revenue", "Vouch sample", "senior", "manager")
    with pytest.raises(audit.AuditError):
        audit.prepare(session, p.id, "senior", "ok")                # no evidence yet
    audit.add_evidence(session, p.id, "senior", "Invoice scan", content=b"pdf-bytes")
    with pytest.raises(audit.AuditError):
        audit.prepare(session, p.id, "manager", "ok")               # wrong preparer
    audit.prepare(session, p.id, "senior", "No exceptions")
    with pytest.raises(audit.AuditError):
        audit.review(session, p.id, "senior")
    with pytest.raises(audit.AuditError):
        audit.complete_engagement(session, e.id, "partner")
    audit.review(session, p.id, "manager")
    audit.complete_engagement(session, e.id, "partner")
    assert e.status == "COMPLETED"
    assert len(audit.trail(session, e.id)) >= 4
    c = audit.add_confirmation(session, e.id, "BANK", "Fictional Bank", 1000)
    audit.record_confirmation(session, c.id, 900)
    s = audit.confirmation_summary(session, e.id)
    assert s["exceptions"] == 1 and s["rows"][0]["difference"] == D("-100.00")


# ---- B cost records linked to transactions
def test_cost_records_must_link_to_posted_entries(session):
    draft = create_entry(session, date=date(2025, 12, 21), description="draft", user="acct",
                         lines=[{"account": "6110", "debit": 1000}, {"account": "2110", "credit": 1000}])
    with pytest.raises(costing.CostError):
        costing.add_cost_record(session, "MFG", "P1", "MATERIAL", "2025-12", 500, draft.id)
    e = _posted(session, 1000)
    costing.add_cost_record(session, "MFG", "P1", "MATERIAL", "2025-12", 600, e.id)
    with pytest.raises(costing.CostError):
        costing.add_cost_record(session, "MFG", "P1", "LABOR", "2025-12", 500, e.id)    # would exceed 1000
    costing.add_cost_record(session, "MFG", "P1", "LABOR", "2025-12", 400, e.id)
    assert costing.costs_by(session, "MFG", "P1")["MATERIAL"] == D("600.00")
    assert costing.unlinked_cost_records(session) == []


def test_project_position_uses_ipc_and_variations(session):
    p = session.execute(select(m.Project).where(m.Project.contract_value > 0)).scalars().first()
    e = _posted(session, 50000)
    costing.add_cost_record(session, "CONTRACT", p.code, "MATERIAL", "2025-12", 50000, e.id, tenant="tx")
    session.add_all([t.Ipc(project_id=p.id, number=1, date=date(2025, 6, 1), cumulative_work_done=100000, retention_pct=0.1, tenant_id="tx"),
                     t.Ipc(project_id=p.id, number=2, date=date(2025, 9, 1), cumulative_work_done=300000, retention_pct=0.1, tenant_id="tx"),
                     t.VariationOrder(project_id=p.id, code="VO1", kind="VO", value=20000, status="APPROVED", tenant_id="tx"),
                     t.VariationOrder(project_id=p.id, code="CL1", kind="CLAIM", value=99000, status="SUBMITTED", tenant_id="tx"),
                     t.BoqItem(project_id=p.id, code="B1", qty=1, rate=1, budget_cost=200000, tenant_id="tx")])
    session.flush()
    pos = costing.project_position(session, p.id, tenant="tx")
    assert pos["certified_to_date"] == D("300000.00") and pos["retention_held"] == D("30000.00")
    assert pos["approved_variations"] == D("20000.00") and pos["claims_not_approved"] == D("99000.00")
    assert pos["gross_profit_to_date"] == D("250000.00") and pos["percent_complete_cost"] == D("25.00")
    assert costing.project_position(session, p.id, tenant="other")["certified_to_date"] == 0     # tenant isolation


# ---- D bank reconciliation
def _bank(session):
    a = m.Account(code="1199", name_en="Test bank", name_ar="بنك اختبار", type="ASSET", subtype="bank", normal_side="D")
    session.add(a)
    ba = m.BankAccount(code="TB1", name="Test bank", bank="Fictional", gl_code="1199")
    session.add(ba)
    session.flush()
    return ba


def test_bank_import_duplicates_matching_and_approval(session):
    ba = _bank(session)
    for amt, d in ((1500, date(2025, 12, 10)), (-400, date(2025, 12, 12)), (777, date(2025, 12, 15))):
        e = create_entry(session, date=d, description="bank txn %s" % amt, user="acct",
                         lines=[{"account": "1199", "debit": amt} if amt > 0 else {"account": "1199", "credit": -amt},
                                {"account": "2110", "credit": amt} if amt > 0 else {"account": "2110", "debit": -amt}])
        submit_entry(session, e, "acct"); approve_entry(session, e, "chief", "CHIEF_ACCOUNTANT"); post_entry(session, e, "chief2")
    csv = (b"date,description,amount,reference\n2025-12-10,Deposit,1500.00,R1\n2025-12-13,Cheque,-400.00,R2\n"
           b"2025-12-10,Deposit,1500.00,R1\n2025-12-20,Bank fee,-25.00,R3\n")
    b = control.import_statement(session, ba.id, csv, "stmt.csv", "clerk")
    assert b.lines_new == 3 and b.lines_duplicate == 1                       # in-file duplicate dropped
    with pytest.raises(control.ControlError):
        control.import_statement(session, ba.id, csv, "stmt.csv", "clerk")  # same file again
    assert control.auto_match(session, ba.id) == 2                           # 777 has no statement line; fee has no GL line
    r = control.reconciliation(session, ba.id, date(2025, 12, 31), D("1075.00"))
    assert [x["amount"] for x in r["statement_unmatched"]] == [D("-25.00")]
    assert [x["amount"] for x in r["gl_unmatched"]] == [D("777.00")]
    assert r["gl_balance"] == D("1877.00") and r["unexplained"] == D("0.00") and r["reconciled"]
    bad = control.reconciliation(session, ba.id, date(2025, 12, 31), D("1000.00"))
    assert bad["unexplained"] == D("75.00") and not bad["reconciled"]
    with pytest.raises(control.ControlError):
        control.approve_reconciliation(session, b.id, "clerk", date(2025, 12, 31), D("1075.00"))   # maker == checker
    with pytest.raises(control.ControlError):
        control.approve_reconciliation(session, b.id, "chief", date(2025, 12, 31), D("1000.00"))   # unexplained
    control.approve_reconciliation(session, b.id, "chief", date(2025, 12, 31), D("1075.00"))
    assert b.status == "APPROVED"


def test_statement_parse_debit_credit_columns():
    rows = control.parse_statement(b"date,description,debit,credit\n2025-01-02,x,50,\n2025-01-03,y,,70\n", "a.csv")
    assert [r["amount"] for r in rows] == [D("-50.00"), D("70.00")]
    with pytest.raises(control.ControlError):
        control.parse_statement(b"a,b\n1,2\n", "a.csv")
    with pytest.raises(control.ControlError):
        control.parse_statement(b"x", "a.pdf")


def test_ar_ap_reports_run_on_seeded_ledger(session):
    as_of = date(2025, 12, 31)
    ar = control.ar_aging(session, as_of)
    assert ar and all(sum(r["buckets"].values()) == r["total"] for r in ar)
    fc = control.collection_forecast(session, as_of)
    assert fc["total"] == sum((r["total"] for r in ar), D("0"))
    ap = control.ap_aging(session, as_of)
    plan = control.payment_proposal(session, as_of, 10**9)
    assert plan["deferred"] == 0 and plan["total"] == sum((r["total"] for r in ap), D("0"))
    small = control.payment_proposal(session, as_of, 1000)
    assert small["total"] <= D("1000")
    control.duplicate_invoices(session)
    control.overdue_alerts(session, as_of)


# ---- C tax with DB
def test_tax_config_versioning_and_unverified_flag(session):
    assert D("0.15") == tax.rate(session, "vat.standard_rate", date(2025, 6, 1))
    tax.set_rate(session, "vat.standard_rate", "0.20", date(2030, 1, 1), "hypothetical change for test", "admin")
    assert tax.rate(session, "vat.standard_rate", date(2029, 12, 31)) == D("0.15")
    assert tax.rate(session, "vat.standard_rate", date(2030, 1, 1)) == D("0.20")
    assert "zakat.rate" in tax.unverified_rates(session)
    tax.verify_rate(session, "zakat.rate", date(2020, 7, 1), "tax.manager")
    assert "zakat.rate" not in tax.unverified_rates(session)
    with pytest.raises(tax.TaxError):
        tax.rate(session, "wht.unknown", date(2025, 1, 1))


def test_wht_calc_and_vat_return_matches_subledger(session):
    w = tax.wht_calc(session, 10000, "royalties", False, date(2025, 5, 1))
    assert w["withheld"] == D("1500.00") and w["net_paid"] == D("8500.00")
    g = tax.wht_calc(session, 8500, "royalties", False, date(2025, 5, 1), grossed_up=True)
    assert g["gross"] == D("10000.00") and g["withheld"] == D("1500.00")
    assert tax.wht_calc(session, 1000, "royalties", True, date(2025, 5, 1))["withheld"] == D("0.00")
    r = tax.vat_return(session, date(2025, 1, 1), date(2025, 12, 31))
    docs = session.execute(select(m.Document).where(m.Document.status == "POSTED", m.Document.date >= date(2025, 1, 1),
                                                    m.Document.date <= date(2025, 12, 31))).scalars().all()
    exp_out = sum((D(d.vat) * (1 if d.kind == "AR_INV" else -1) for d in docs if d.kind in ("AR_INV", "AR_CN")), D("0"))
    exp_in = sum((D(d.vat) * (1 if d.kind == "AP_INV" else -1) for d in docs if d.kind in ("AP_INV", "AP_DN")), D("0"))
    assert r["output_vat"] == exp_out and r["input_vat"] == exp_in and r["net_vat_payable"] == exp_out - exp_in
    tax.vat_exceptions(session, date(2025, 1, 1), date(2025, 12, 31))


def test_zatca_workflow_is_local_only(session):
    from app.p2 import compliance as c2
    from datetime import datetime as dt
    xml = c2.build_xml("ZT-1", dt(2025, 12, 1, 10), "Seller", "399999999900003", "Buyer", D("100.00"), D("15.00"), D("115.00"))
    s1 = tax.queue_submission(session, "ZT-1", "REPORTING")
    s2 = tax.queue_submission(session, "ZT-2", "CLEARANCE")
    lookup = lambda n: xml if n == "ZT-1" else xml.replace("ZT-2", "ZT-2")
    class Down(tax.ZatcaClient):
        pass
    res = tax.process_queue(session, Down(), lookup, max_attempts=2)
    assert all(st == "FAILED" for _, st in res)
    tax.process_queue(session, Down(), lookup, max_attempts=2)
    tax.process_queue(session, Down(), lookup, max_attempts=2)          # third pass: attempts exhausted, no change
    assert s1.attempts == 2 and "not connected" in s1.last_error
    assert len(tax.failed_submissions(session)) == 2
    assert tax.connection_status(session)["production_certified"] is False
    with pytest.raises(tax.TaxError):
        tax.queue_submission(session, "X", "BOTH")
    s3 = tax.queue_submission(session, "ZT-3", "REPORTING")
    tax.process_queue(session, tax.SandboxStub(), lambda n: xml.replace("<", "<", 1))
    assert s3.status in ("ACCEPTED", "REJECTED")


# ---- E / G
def test_budget_versions_and_policy_review(session):
    v1 = fpa.create_version(session, "FY26", "ANNUAL", 2026, [dict(account_code="4101", month=1, amount=100)], "planner")
    with pytest.raises(fpa.FpaError):
        fpa.approve_version(session, v1.id, "planner")
    fpa.approve_version(session, v1.id, "cfo")
    with pytest.raises(fpa.FpaError):
        fpa.create_version(session, "FY26", "ANNUAL", 2026, [], "planner")        # revision needs a reason
    v2 = fpa.create_version(session, "FY26", "ANNUAL", 2026, [dict(account_code="4101", month=1, amount=120)], "planner", reason="Q1 reforecast")
    fpa.approve_version(session, v2.id, "cfo")
    assert v1.status == "SUPERSEDED" and v2.version == 2 and fpa.version_totals(session, v2.id)["4101"][0] == D("120.00")
    p = ifrs3.propose_policy(session, "IAS16", "measurement_model", "REVALUATION", date(2026, 1, 1), "acct", "class of land")
    assert ifrs3.effective_policy(session, "IAS16", "measurement_model", date(2026, 6, 1)) is None     # unapproved never applies
    with pytest.raises(ifrs3.IfrsError):
        ifrs3.review_policy(session, p.id, "acct")
    ifrs3.review_policy(session, p.id, "reviewer")
    assert ifrs3.effective_policy(session, "IAS16", "measurement_model", date(2026, 6, 1)) == "REVALUATION"


def test_revaluation_journal_balances(session):
    a = session.execute(select(m.FixedAsset).where(m.FixedAsset.disposal_date.is_(None))).scalars().first()
    out = ifrs3.revaluation_journal(session, a.id, date(2025, 12, 31), D(a.cost) + 50000, "acct")
    e = session.execute(select(m.JournalEntry).where(m.JournalEntry.ref == out["entry_ref"])).scalars().one()
    dr = sum((D(l.debit) for l in e.lines), D("0")); cr = sum((D(l.credit) for l in e.lines), D("0"))
    assert dr == cr and dr > 0 and e.status == "DRAFT"
    assert out["result"]["new_carrying"] == D(a.cost) + 50000


# ---- L warehouse
def test_warehouse_etl_reconciles_to_ledger_and_views_work(session):
    out = dw.run_etl(session)
    assert out["status"] == "OK", out["checks"]
    assert all(c["ok"] for c in out["checks"])
    n = session.execute(text("select count(*) from v_pbi_trial_balance")).scalar()
    assert n > 0
    tb = session.execute(text("select sum(debit), sum(credit) from v_pbi_trial_balance")).one()
    assert abs(float(tb[0]) - float(tb[1])) < 0.005
    assert session.execute(text("select count(*) from v_pbi_kpi where kpi='ebitda_margin_pct'")).scalar() >= 1
    csv = dw.export_dataset(session, "v_pbi_income_statement")
    assert csv.startswith(b"\xef\xbb\xbfyear,month")


def test_kpi_figures_reconcile_with_phase1_kpis(session):
    from app.kpis import compute_kpis
    f = kpi.figures(session, 2025)
    rev = [k for k in compute_kpis(session, 2025) if k["key"] == "revenue"][0]["value"]
    assert abs(f["revenue"] - float(rev)) < 0.01
    ext = kpi.extended(f)
    assert abs(ext["current_ratio"]["value"] - float([k for k in compute_kpis(session, 2025) if k["key"] == "current_ratio"][0]["value"])) < 0.01
    assert kpi.drill_down(session, "revenue", 2025, limit=5)


# ---- tenancy
def test_tenant_scoping(session):
    session.add_all([t.AuditEngagement(code="TA-1", client="A", period_start=date(2025, 1, 1), period_end=date(2025, 12, 31), tenant_id="a"),
                     t.AuditEngagement(code="TB-1", client="B", period_start=date(2025, 1, 1), period_end=date(2025, 12, 31), tenant_id="b")])
    session.flush()
    rows = session.execute(tenancy.scoped(t.AuditEngagement, "a")).scalars().all()
    assert [r.code for r in rows if r.code.startswith("T")] == ["TA-1"]
    with pytest.raises(ValueError):
        tenancy.scoped(m.Account, "a")
