"""Migration 003 (v2.2.0): p4_* tables, new roles' demo users, VAT/period helper accounts."""
from ..db import Base  # engine unused: tables are created on the migration session connection
from . import models as t  # noqa: F401


def m003(session):
    # create on the migration session's own connection; a second connection deadlocks SQLite
    Base.metadata.create_all(bind=session.connection())
    from ..security import hash_password
    from . import rbac
    import os
    pw = os.getenv("ALFA_DEMO_PASSWORD")
    if pw:
        rbac.ensure_users(session, hash_password(pw))
    session.flush()
