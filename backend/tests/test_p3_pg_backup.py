import os
import shutil
import pytest

URL = os.getenv("TEST_DATABASE_URL", "")
PG_BIN = os.getenv("PG_BIN_DIR", "")
pytestmark = pytest.mark.skipif(not URL.startswith("postgresql") or not PG_BIN, reason="needs PostgreSQL TEST_DATABASE_URL and PG_BIN_DIR")


def test_pg_backup_and_restore_to_scratch(seeded_db, tmp_path):
    from sqlalchemy import create_engine, text
    from app.p3 import security3
    b = security3.pg_backup(URL, str(tmp_path), pg_dump=os.path.join(PG_BIN, "pg_dump"))
    assert b["bytes"] > 1000 and len(b["sha256"]) == 64
    base = URL.rsplit("/", 1)[0]
    admin = create_engine(base + "/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text("drop database if exists alfa_scratch"))
        c.execute(text("create database alfa_scratch encoding 'UTF8' template template0"))
    r = security3.pg_verify_restore(b["file"], base + "/alfa_scratch", pg_restore=os.path.join(PG_BIN, "pg_restore"))
    live = create_engine(URL)
    with live.connect() as c:
        n = c.execute(text("select count(*) from journal_entries")).scalar()
    assert r["counts"]["journal_entries"] == n and n > 0
