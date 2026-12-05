"""Versioned Phase 2 schema migrations, recorded in p2_schema_migrations.

001_phase2_schema: creates every Phase 2 table (idempotent via create_all) and records the version.
The matching human-readable DDL lives in backend/migrations/001_phase2_schema.sql.

Adding a migration: append (version, name, callable) to MIGRATIONS; apply() runs pending ones in
order inside the caller's transaction.
"""
from datetime import datetime

from sqlalchemy import select

from ..db import Base
from . import models as p  # noqa: F401 - registers tables on Base


def _m001(session):
    from ..db import engine
    Base.metadata.create_all(engine)


def _m002(session):
    from ..p3.migrate import m002
    m002(session)


def _m003(session):
    from ..p4.migrate import m003
    m003(session)


MIGRATIONS = [
    ("001", "phase2_schema", _m001),
    ("002", "phase3_schema_v2_1_0", _m002),
    ("003", "v2_2_0_schema", _m003),
]


def applied(session) -> set:
    return {r.version for r in session.execute(select(p.SchemaMigration)).scalars()}


def status(session) -> list:
    done = {r.version: r for r in session.execute(select(p.SchemaMigration)).scalars()}
    return [dict(version=v, name=n, applied=v in done,
                 applied_at=str(done[v].applied_at) if v in done else None)
            for v, n, _ in MIGRATIONS]


def apply(session) -> dict:
    done = applied(session)
    ran = []
    for v, n, fn in MIGRATIONS:
        if v in done:
            continue
        fn(session)
        session.add(p.SchemaMigration(version=v, name=n, applied_at=datetime.utcnow()))
        ran.append(v)
    session.flush()
    return dict(applied=ran, pending=[v for v, _, _ in MIGRATIONS if v not in done and v not in ran])
