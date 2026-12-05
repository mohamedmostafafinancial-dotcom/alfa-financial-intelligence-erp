"""Shared test database.

Default: a throwaway SQLite file. Set TEST_DATABASE_URL=postgresql://... to run the whole
suite against PostgreSQL instead (the database is wiped and re-seeded once per pytest session).
"""
import os
import subprocess
import sys

import pytest

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQLITE_PATH = os.path.join(BACKEND, "alfa_erp_test_shared.db")
TEST_URL = os.getenv("TEST_DATABASE_URL") or f"sqlite:///{SQLITE_PATH}"
os.environ["DATABASE_URL"] = TEST_URL     # must be set before app.db is first imported
DB_PATH = SQLITE_PATH
IS_PG = TEST_URL.startswith("postgresql")


@pytest.fixture(scope="session")
def seeded_db():
    if not IS_PG and os.path.exists(SQLITE_PATH):
        os.remove(SQLITE_PATH)
    env = dict(os.environ, DATABASE_URL=TEST_URL)
    r = subprocess.run([sys.executable, "-W", "ignore", "-m", "app.seed", "--reset"],
                       cwd=BACKEND, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    yield TEST_URL
    if not IS_PG and os.path.exists(SQLITE_PATH):
        os.remove(SQLITE_PATH)


@pytest.fixture()
def session(seeded_db):
    from app.db import SessionLocal
    s = SessionLocal()
    try:
        yield s
    finally:
        s.rollback()
        s.close()


@pytest.fixture(scope="session")
def client(seeded_db):
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)
