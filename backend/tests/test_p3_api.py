import io
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(seeded_db):
    from app.api import app
    return TestClient(app)


ROLES = {"admin": "SYSTEM_ADMIN", "auditor": "INTERNAL_AUDITOR", "accountant": "ACCOUNTANT", "cost.controller": "COST_CONTROLLER"}


def login(client, u):
    # signed token for the seeded user's role (avoids interacting with lockouts from other tests)
    from app.security import make_token
    return {"Authorization": "Bearer " + make_token(u, ROLES[u])}


def test_kpis_and_rbac(client):
    assert client.get("/api/p3/kpis").status_code == 401
    h = login(client, "admin")
    r = client.get("/api/p3/kpis", headers=h)
    assert r.status_code == 200 and r.json()["figures"]["revenue"] > 0


def test_advisory_all_formats(client, seeded_db):
    h = login(client, "admin")
    keys = [x["key"] for x in client.get("/api/p3/advisory", headers=h).json()]
    assert len(keys) == 12
    magic = {"pdf": b"%PDF", "xlsx": b"PK", "docx": b"PK"}
    for k in keys:
        for fmt, m in magic.items():
            for lang in ("ar", "en"):
                r = client.get(f"/api/p3/advisory/{k}/export", params=dict(fmt=fmt, lang=lang), headers=h)
                assert r.status_code == 200, (k, fmt, lang, r.text[:200])
                assert r.content.startswith(m) and len(r.content) > 500


def test_advisory_unknown_and_forbidden(client):
    h = login(client, "admin")
    assert client.get("/api/p3/advisory/nope/export", headers=h).status_code == 404
    from app.security import PERMISSIONS
    role = next(r for r in ["ACCOUNTANT", "COST_CONTROLLER"] if r not in PERMISSIONS["p3.advisory"])
    users = {"ACCOUNTANT": "accountant", "COST_CONTROLLER": "cost.controller"}
    h2 = login(client, users[role])
    assert client.get("/api/p3/advisory", headers=h2).status_code == 403


def test_audit_endpoints_restricted(client):
    ha = login(client, "auditor")
    assert client.get("/api/p3/security/audit-chain", headers=ha).status_code == 200
    h = login(client, "cost.controller")
    assert client.get("/api/p3/security/audit-chain", headers=h).status_code == 403
    assert client.post("/api/p3/dw/refresh", headers=ha).status_code == 403
