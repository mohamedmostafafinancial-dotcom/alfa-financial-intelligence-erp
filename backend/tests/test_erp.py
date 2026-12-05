"""Pytest suite: engine invariants, workflow rules, the seeded dataset's exact
figures, the 12 reconciliations and the API's RBAC enforcement."""
import os
import subprocess
import sys
from datetime import date
from decimal import Decimal

import pytest

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BACKEND, "alfa_erp_test.db")


@pytest.fixture(scope="session")
def seeded_db():
    """Seed a throwaway database once for the whole test session."""
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{DB_PATH}")
    r = subprocess.run([sys.executable, "-W", "ignore", "-m", "app.seed", "--reset"],
                       cwd=BACKEND, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH}"
    yield DB_PATH
    os.remove(DB_PATH)


@pytest.fixture()
def session(seeded_db):
    from app.db import SessionLocal
    s = SessionLocal()
    try:
        yield s
    finally:
        s.rollback()
        s.close()


# ---------------------------------------------------------------- engine rules
def test_unbalanced_entry_rejected(session):
    from app.accounting import create_entry, AccountingError
    with pytest.raises(AccountingError):
        create_entry(session, date=date(2025, 12, 30), description="bad", user="t",
                     lines=[{"account": "6101", "debit": 100}, {"account": "1102", "credit": 99}])


def test_workflow_and_segregation(session):
    from app.accounting import (create_entry, submit_entry, approve_entry, post_entry,
                                reverse_entry, AccountingError)
    e = create_entry(session, date=date(2025, 12, 29), description="workflow test", user="acct",
                     lines=[{"account": "6110", "debit": 500}, {"account": "2110", "credit": 500}])
    submit_entry(session, e, "acct")
    with pytest.raises(AccountingError):  # creator cannot approve
        approve_entry(session, e, "acct", "CHIEF_ACCOUNTANT")
    approve_entry(session, e, "chief", "CHIEF_ACCOUNTANT")
    with pytest.raises(AccountingError):  # creator cannot post
        post_entry(session, e, "acct")
    post_entry(session, e, "chief")
    assert e.status == "POSTED"
    rev = reverse_entry(session, e, "chief", reason="test reversal")
    assert rev.status == "POSTED" and e.reversed_by_id == rev.id
    with pytest.raises(AccountingError):  # already reversed
        reverse_entry(session, e, "chief")


def test_period_lock_blocks_posting(session):
    from app.accounting import create_entry, AccountingError
    with pytest.raises(AccountingError):  # January 2025 is locked in the seed
        create_entry(session, date=date(2025, 1, 15), description="locked period", user="t", post=True,
                     lines=[{"account": "6110", "debit": 10}, {"account": "2110", "credit": 10}])


def test_immutability_guard(session):
    from sqlalchemy import select
    from app import models as m
    line = session.execute(select(m.JournalLine).join(m.JournalEntry)
                           .where(m.JournalEntry.status == "POSTED")).scalars().first()
    line.debit = line.debit + 1
    with pytest.raises(Exception):
        session.flush()
    session.rollback()


def test_audit_chain_valid(session):
    from app.accounting import verify_audit_chain
    ok, broken = verify_audit_chain(session)
    assert ok, f"audit chain broken at {broken}"


# ---------------------------------------------------------------- exact dataset figures
@pytest.mark.parametrize("prefix,side,expected", [
    ("41", "c", 12000000), ("51", "d", 8100000), ("61", "d", 2400000), ("69", "d", 300000),
    ("81", "d", 250000), ("91", "d", 50000),
])
def test_pl_figures(session, prefix, side, expected):
    from app.ledger import balance
    v = balance(session, prefix, upto=date(2025, 12, 31), side=side, since=date(2025, 1, 1))
    assert v == Decimal(expected), f"{prefix}: {v}"


@pytest.mark.parametrize("code,side,expected", [
    ("1201", "d", 2400000), ("2101", "c", 1450000), ("1102", "d", 790000),
])
def test_bs_figures(session, code, side, expected):
    from app.ledger import balance
    assert balance(session, code, upto=date(2025, 12, 31), side=side) == Decimal(expected)


def test_exact_statement_figures(session):
    from app.reports import run_report
    meta = run_report(session, "income-statement")["meta"]
    assert meta["revenue"] == Decimal("12000000.00")
    assert meta["ebitda"] == Decimal("1500000.00")
    assert meta["net_profit"] == Decimal("900000.00")
    bs = run_report(session, "balance-sheet")["meta"]
    assert bs["total_assets"] == Decimal("6200000.00") and bs["balanced"]
    cf = run_report(session, "cash-flow")["meta"]
    assert (cf["operating"], cf["investing"], cf["financing"]) == (
        Decimal("900000.00"), Decimal("-450000.00"), Decimal("-100000.00"))
    assert cf["reconciles"]


def test_all_reports_run(session):
    from app.reports import REGISTRY, run_report
    assert len(REGISTRY) >= 40
    for key in REGISTRY:
        r = run_report(session, key)
        assert "rows" in r and "columns" in r, key


def test_twelve_reconciliations(session):
    from app.validate import run_all
    results = run_all(session)
    assert len(results) == 12
    failed = [r.name for r in results if not r.ok]
    assert not failed, failed


# ---------------------------------------------------------------- API
@pytest.fixture()
def client(seeded_db):
    from fastapi.testclient import TestClient
    from app.api import app
    return TestClient(app)


def _token(client, username):
    r = client.post("/api/auth/login", json={"username": username, "password": "Demo@2025!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_api_auth_and_rbac(client):
    assert client.get("/api/kpis").status_code == 401
    h_acc = _token(client, "accountant")
    assert client.get("/api/kpis", headers=h_acc).status_code == 200
    assert client.get("/api/audit", headers=h_acc).status_code == 403  # lacks audit.view
    h_fm = _token(client, "finance.manager")
    assert client.get("/api/audit", headers=h_fm).status_code == 200


def test_api_workflow_endpoints(client):
    h_acc = _token(client, "accountant")
    h_chief = _token(client, "chief.accountant")
    body = {"date": "2025-12-29", "description": "api workflow test",
            "lines": [{"account": "6110", "debit": 250}, {"account": "2110", "credit": 250}]}
    r = client.post("/api/journal", json=body, headers=h_acc)
    assert r.status_code == 201, r.text
    ref = r.json()["ref"]
    assert client.post(f"/api/journal/{ref}/submit", headers=h_acc).json()["status"] == "SUBMITTED"
    assert client.post(f"/api/journal/{ref}/approve", headers=h_acc).status_code == 403  # RBAC
    # SoD: the creator cannot approve even with an approver role
    r2 = client.post("/api/journal", json=body, headers=h_chief)
    ref2 = r2.json()["ref"]
    client.post(f"/api/journal/{ref2}/submit", headers=h_chief)
    assert client.post(f"/api/journal/{ref2}/approve", headers=h_chief).status_code == 400
    assert client.post(f"/api/journal/{ref}/approve", headers=h_chief).json()["status"] == "APPROVED"
    assert client.post(f"/api/journal/{ref}/post", headers=h_chief).json()["status"] == "POSTED"
    r = client.post(f"/api/journal/{ref}/reverse", json={"reason": "api test"}, headers=h_chief)
    assert r.status_code == 200 and r.json()["entry_type"] == "REVERSAL"


def test_api_exports(client):
    h = _token(client, "finance.manager")
    r = client.get("/api/reports/income-statement/export.xlsx", headers=h)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    r = client.get("/api/reports/income-statement/export.pdf", headers=h)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
