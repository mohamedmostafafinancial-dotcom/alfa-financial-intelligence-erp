import os
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, text

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run(env_extra, tmp_path, *args):
    env = dict(os.environ, **env_extra)
    return subprocess.run([sys.executable, "-W", "ignore", "-m", "app.p4.demo", "--dir", str(tmp_path)] + list(args),
                          cwd=BACKEND, env=env, capture_output=True, text=True)


def test_demo_refuses_without_flag(tmp_path):
    env = {"DATABASE_URL": "sqlite:///" + str(tmp_path / "prod.db")}
    env.pop("ALFA_DEMO_ENV", None)
    r = subprocess.run([sys.executable, "-m", "app.p4.demo", "--dir", str(tmp_path), "--company", "trading"], cwd=BACKEND,
                       env={k: v for k, v in dict(os.environ, **env).items() if k != "ALFA_DEMO_ENV"}, capture_output=True, text=True)
    assert r.returncode != 0 and "ALFA_DEMO_ENV" in (r.stderr + r.stdout)


def test_five_separate_balanced_labelled_demo_databases(tmp_path):
    prod = "sqlite:///" + str(tmp_path / "prod_untouched.db")
    r = _run({"ALFA_DEMO_ENV": "1", "DATABASE_URL": prod}, tmp_path)
    assert r.returncode == 0, r.stderr[-1500:]
    assert not (tmp_path / "prod_untouched.db").exists()          # demo never touches the working database
    files = sorted(p.name for p in tmp_path.glob("alfa_demo_*.db"))
    assert files == ["alfa_demo_catering.db", "alfa_demo_contracting.db", "alfa_demo_logistics.db",
                     "alfa_demo_manufacturing.db", "alfa_demo_trading.db"]
    assert r.stdout.count("DEMO DATA – NOT REAL COMPANY FINANCIAL INFORMATION") == 5
    for f in files:
        e = create_engine("sqlite:///" + str(tmp_path / f))
        with e.connect() as c:
            d, cr = c.execute(text("SELECT SUM(debit), SUM(credit) FROM journal_lines")).one()
            assert d == cr and d > 0
            assert c.execute(text("SELECT count(*) FROM audit_log WHERE action='DEMO_LABEL' AND detail LIKE '%DEMO DATA – NOT REAL COMPANY FINANCIAL INFORMATION%'")).scalar() == 1
            assert c.execute(text("SELECT count(*) FROM customers")).scalar() >= 5
            assert c.execute(text("SELECT count(*) FROM p4_employees")).scalar() >= 5


def test_demo_refuses_same_url_as_database_url(tmp_path):
    url = "sqlite:///" + str(tmp_path / "alfa_demo_trading.db")
    r = _run({"ALFA_DEMO_ENV": "1", "DATABASE_URL": url}, tmp_path, "--company", "trading")
    assert r.returncode != 0
