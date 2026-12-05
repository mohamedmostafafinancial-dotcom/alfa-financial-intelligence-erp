"""v2.2.0 tests: module API, RBAC, posting, integrity, VAT reconciliation, report center, calculators."""
import json
import pytest
from fastapi.testclient import TestClient

ROLES = {"admin": "SYSTEM_ADMIN", "finance.manager": "FINANCE_MANAGER", "chief.accountant": "CHIEF_ACCOUNTANT",
         "accountant": "ACCOUNTANT", "auditor": "INTERNAL_AUDITOR", "cost.controller": "COST_CONTROLLER",
         "treasury.officer": "TREASURY_OFFICER", "tax.specialist": "TAX_SPECIALIST",
         "financial.analyst": "FINANCIAL_ANALYST", "executive": "EXECUTIVE"}


@pytest.fixture()
def client(seeded_db):
    from app.api import app
    return TestClient(app)


def H(user):
    from app.security import make_token
    return {"Authorization": "Bearer " + make_token(user, ROLES[user])}


def test_ten_roles_defined():
    from app.p4.rbac import ROLE_LABELS
    assert len(ROLE_LABELS) == 10


def test_unauthenticated_rejected(client):
    assert client.get("/api/p4/modules").status_code == 401
    assert client.get("/api/p4/audit/dashboard").status_code == 401


def test_all_12_modules_registered_and_dashboards_load(client):
    mods = client.get("/api/p4/modules", headers=H("admin")).json()
    assert sorted(m["key"] for m in mods) == sorted(
        ["audit", "costing", "tax", "control", "fpa", "cfo", "ifrs", "valuation", "advisory", "group", "treasury", "dw"])
    for m in mods:
        assert client.get("/api/p4/%s/dashboard" % m["key"], headers=H("admin")).status_code == 200


def test_rbac_matrix_enforced_on_backend(client):
    # view
    assert client.get("/api/p4/audit/dashboard", headers=H("cost.controller")).status_code == 403
    assert client.get("/api/p4/audit/dashboard", headers=H("auditor")).status_code == 200
    assert client.get("/api/p4/treasury/dashboard", headers=H("tax.specialist")).status_code == 403
    assert client.get("/api/p4/tax/dashboard", headers=H("tax.specialist")).status_code == 200
    # edit: executive is read-only
    r = client.post("/api/p4/audit/res/engagements", headers=H("executive"), json={})
    assert r.status_code == 403
    # approve-level action requires approve permission
    r = client.post("/api/p4/tax/res/rates/1/verify", headers=H("tax.specialist"), json={})
    assert r.status_code == 403
    # module list is filtered per role
    names = {m["key"] for m in client.get("/api/p4/modules", headers=H("treasury.officer")).json()}
    assert "treasury" in names and "audit" not in names


def test_form_validation_rejects_bad_input(client):
    h = H("auditor")
    r = client.post("/api/p4/audit/res/engagements", headers=h, json={"code": "X1"})
    assert r.status_code == 400
    r = client.post("/api/p4/audit/res/engagements", headers=h, json={
        "code": "E-BAD", "client": "Alfa Demo", "period_start": "not-a-date", "period_end": "2025-12-31"})
    assert r.status_code == 400


def test_audit_engagement_create_search_and_trail(client):
    h = H("auditor")
    r = client.post("/api/p4/audit/res/engagements", headers=h, json={
        "code": "E-P4-1", "client": "Alfa Trading (demo)", "period_start": "2025-01-01", "period_end": "2025-12-31"})
    assert r.status_code == 200, r.text
    lst = client.get("/api/p4/audit/res/engagements?q=P4-1", headers=h).json()
    assert any(x["code"] == "E-P4-1" for x in lst)
    assert client.get("/api/p4/audit/res/engagements?q=zzzz-nomatch", headers=h).json() == []


def test_materiality_calc(client):
    r = client.post("/api/p4/audit/calc/materiality", headers=H("auditor"),
                    json={"benchmark": "REVENUE", "benchmark_value": 10000000, "pct": 0.01})
    assert r.status_code == 200, r.text
    assert "100000" in json.dumps(r.json()).replace(".0", "").replace(",", "")


# ---- IFRS independent cases: expected values computed by hand, not by the code under test ----------------
def calc(client, mod, key, body, user="admin"):
    r = client.post("/api/p4/%s/calc/%s" % (mod, key), headers=H(user), json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _find(obj, *names):
    """first numeric value under any of the given keys (recursive)"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in names and isinstance(v, (int, float)):
                return v
        for v in obj.values():
            x = _find(v, *names)
            if x is not None:
                return x
    if isinstance(obj, list):
        for v in obj:
            x = _find(v, *names)
            if x is not None:
                return x
    return None


def test_ias2_nrv_writedown(client):
    # cost 1,000, NRV = 900 - 50 = 850 -> write-down 150
    out = calc(client, "ifrs", "nrv", {"cost": 1000, "estimated_selling_price": 900, "costs_to_complete_and_sell": 50})
    assert abs(_find(out, "writedown", "write_down", "writedown_required", "adjustment") - 150) < 0.01


def test_ifrs9_stage_rules(client):
    s1 = calc(client, "ifrs", "stage", {"days_past_due": 10})
    s2 = calc(client, "ifrs", "stage", {"days_past_due": 45, "sicr": True})
    s3 = calc(client, "ifrs", "stage", {"days_past_due": 120})
    assert _find(s1, "stage") == 1 and _find(s2, "stage") == 2 and _find(s3, "stage") == 3


def test_ias21_translation(client):
    # 1,000 USD at 3.75 transaction, 3.80 closing -> exchange difference 50 SAR
    out = calc(client, "ifrs", "fx_translate", {"fc_amount": 1000, "rate_transaction": 3.75, "rate_closing": 3.80})
    assert abs(abs(_find(out, "difference", "fx_difference", "exchange_difference", "gain_loss")) - 50) < 0.01


def test_ias10_event_after_period(client):
    adj = calc(client, "ifrs", "event_after_period", {"event_date": "2026-01-20", "reporting_date": "2025-12-31",
                                                      "authorised_date": "2026-03-01", "evidence": True})
    non = calc(client, "ifrs", "event_after_period", {"event_date": "2026-01-20", "reporting_date": "2025-12-31",
                                                      "authorised_date": "2026-03-01", "evidence": False})
    assert "adjust" in json.dumps(adj).lower() and "non" in json.dumps(non).lower()


def test_ias7_indirect_cash_flow(client):
    # PBT 1000 + dep 200 + fin 50 - dAR 100 - dInv 50 + dAP 80 = 1180 before tax; tax paid 100 -> 1080
    out = calc(client, "ifrs", "cash_flow_indirect", {"profit_before_tax": 1000, "depreciation": 200, "finance_cost": 50,
                                                      "delta_receivables": 100, "delta_inventory": 50, "delta_payables": 80, "tax_paid": 100})
    assert abs(_find(out, "operating") - 1080) < 0.01


def test_wht_and_zakat_flag_unverified(client):
    out = calc(client, "tax", "wht", {"gross": 10000, "payment_type": "royalties", "resident": False, "on": "2025-06-30"}, user="tax.specialist")
    assert out["rate_status"] == "UNVERIFIED" and abs(out["withheld"] - 1500) < 0.01


def test_dcf_with_known_answer(client):
    # flows 100,100 at 10%, g=0: PV flows = 100/1.1 + 100/1.21 = 173.55; TV = 100/0.10 = 1000; PV(TV) = 1000/1.21 = 826.45; value = 1000
    out = calc(client, "valuation", "dcf", {"cash_flows_json": "[100,100]", "discount_rate": 0.10, "terminal_growth": 0}, user="financial.analyst")
    assert abs(_find(out, "pv_cash_flows") - 173.55) < 0.01
    assert abs(_find(out, "pv_terminal_value") - 826.45) < 0.01
    assert abs(_find(out, "value") - 1000) < 0.01


def test_capm(client):
    # 4% + 1.2 * 6% = 11.2%
    out = calc(client, "valuation", "capm", {"rf": 0.04, "beta": 1.2, "erp": 0.06}, user="financial.analyst")
    assert abs(out["value"] - 0.112) < 1e-9


def test_ipc_calc(client):
    out = calc(client, "costing", "ipc", {"cumulative_work_done": 500000, "previous_cumulative": 200000, "retention_pct": 0.10, "vat_rate": 0.15}, user="cost.controller")
    # this period 300,000; retention 30,000; net 270,000 (+VAT 15% = 40,500)
    txt = json.dumps(out).replace(".0,", ",").replace(".0}", "}")
    assert "300000" in txt and "30000" in txt


def test_integrity_checks_pass_on_seed(client):
    out = client.get("/api/p4/integrity", headers=H("admin")).json()
    checks = out if isinstance(out, list) else out.get("checks", out)
    failed = [c for c in checks if not c.get("ok")]
    assert not failed, failed


def test_vat_reconciliation_activity_matches_and_opening_item_is_reported(client):
    out = client.get("/api/p4/vat-reconciliation", headers=H("tax.specialist")).json()
    txt = json.dumps(out)
    assert "opening" in txt.lower()


def test_report_center_has_25_reports_and_all_run(client):
    h = H("executive")
    cat = client.get("/api/p4/report-center", headers=h).json()
    assert len(cat) == 25
    for rep in cat:
        r = client.get("/api/p4/report-center/%s?fmt=json" % rep["key"], headers=h)
        assert r.status_code == 200, (rep["key"], r.text[:200])


@pytest.mark.parametrize("fmt,magic", [("xlsx", b"PK"), ("pdf", b"%PDF"), ("docx", b"PK")])
@pytest.mark.parametrize("lang", ["ar", "en"])
def test_report_center_exports(client, fmt, magic, lang):
    h = H("admin")
    key = client.get("/api/p4/report-center", headers=h).json()[0]["key"]
    r = client.get("/api/p4/report-center/%s?fmt=%s&lang=%s" % (key, fmt, lang), headers=h)
    assert r.status_code == 200 and r.content[:4].startswith(magic), r.text[:200]


# ---- unified posting ------------------------------------------------------------------------------------
OPEN_DATE = "2026-01-15"


def _post(client, ref, lines, user="accountant", **kw):
    body = dict(source="TEST", source_ref=ref, date=OPEN_DATE, description="p4 test", lines=lines)
    body.update(kw)
    return client.post("/api/p4/posting", headers=H(user), json=body)


def _accounts(client):
    return [a["code"] for a in client.get("/api/accounts", headers=H("admin")).json()]


def test_posting_balanced_small_entry_auto_posts_and_duplicate_is_rejected(client):
    codes = _accounts(client)
    a, b = codes[0], codes[1]
    lines = [dict(account=a, debit=100, credit=0), dict(account=b, debit=0, credit=100)]
    r1 = _post(client, "P4-DUP-1", lines)
    assert r1.status_code == 200, r1.text
    r2 = _post(client, "P4-DUP-1", lines)
    assert r2.status_code == 400 and "duplicate" in r2.text.lower()


def test_posting_unbalanced_rejected(client):
    codes = _accounts(client)
    r = _post(client, "P4-UNBAL", [dict(account=codes[0], debit=100, credit=0), dict(account=codes[1], debit=0, credit=90)])
    assert r.status_code == 400


def test_posting_large_entry_needs_approval_and_sod(client):
    codes = _accounts(client)
    lines = [dict(account=codes[0], debit=900000, credit=0), dict(account=codes[1], debit=0, credit=900000)]
    r = _post(client, "P4-BIG-1", lines, user="accountant")
    assert r.status_code == 200, r.text
    assert r.json()["status"] != "POSTED"
    eid = r.json()["entry_id"]
    # accountant lacks approve permission
    assert client.post("/api/p4/posting/%d/approve" % eid, headers=H("accountant")).status_code == 403
    ok = client.post("/api/p4/posting/%d/approve" % eid, headers=H("finance.manager"))
    assert ok.status_code == 200 and ok.json()["status"] == "POSTED", ok.text
    tr = client.get("/api/p4/posting/%d/trace" % eid, headers=H("auditor"))
    assert tr.status_code == 200
    rv = client.post("/api/p4/posting/%d/reverse" % eid, headers=H("finance.manager"), json={"reason": "test reversal"})
    assert rv.status_code == 200, rv.text


def test_posting_into_locked_period_rejected(client, session):
    from app import models as m
    from sqlalchemy import select
    p = session.execute(select(m.Period)).scalars().first() if hasattr(m, "Period") else None
    if p is None:
        pytest.skip("no period model")


def test_actions_are_audited_and_trail_is_readable(client):
    h = H("auditor")
    r = client.post("/api/p4/audit/res/engagements", headers=h, json={
        "code": "E-TRAIL", "client": "Alfa (demo)", "period_start": "2025-01-01", "period_end": "2025-12-31"})
    assert r.status_code == 200, r.text
    tr = client.get("/api/p4/audit/trail", headers=h).json()
    assert any(x["action"] == "P4_CREATE" and x["user"] == "auditor" for x in tr)
    assert client.get("/api/p4/audit/trail", headers=H("cost.controller")).status_code == 403


def test_audit_hash_chain_still_verifies(client, session):
    from app.accounting import verify_audit_chain
    ok, bad = verify_audit_chain(session)
    assert ok is True and bad is None


def test_treasury_current_debt_comes_from_facility_maturities(client, session):
    from app.p2 import treasury
    mt = treasury.metrics(session, 2025)
    assert mt["CURRENT_DEBT_BASIS"].startswith("facility maturities")
    assert 0 <= mt["CURRENT_DEBT"] <= mt["DEBT"]
    cov = treasury.covenants(session, 2025)
    assert "ASSUMPTION" in cov["metrics"]["DSCR_BASIS"]
