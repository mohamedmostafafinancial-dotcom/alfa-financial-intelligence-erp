"""Create or upgrade the schema without seeding demo data (used by the container start and by operators).

    python -m app.migrate_cli                  creates missing tables, records migrations
    ALFA_ADMIN_PASSWORD=... python -m app.migrate_cli     also creates the 'admin' user if it does not exist

No default password exists: without ALFA_ADMIN_PASSWORD no user is created.
"""
import os


def main():
    from . import api  # noqa: F401  (imports every model so Base knows all tables)
    from .db import Base, SessionLocal, engine
    from .p2 import migrate
    Base.metadata.create_all(engine)
    s = SessionLocal()
    try:
        out = migrate.apply(s)
        pw = os.getenv("ALFA_ADMIN_PASSWORD")
        created = False
        if pw:
            from sqlalchemy import select
            from . import models as m
            from .security import hash_password
            if not s.execute(select(m.User).where(m.User.username == "admin")).scalars().first():
                s.add(m.User(username="admin", full_name="System Administrator", full_name_ar="مدير النظام", role="SYSTEM_ADMIN", password_hash=hash_password(pw)))
                created = True
        s.commit()
        print("migrations applied:", out["applied"], "| pending:", out["pending"], "| admin created:", created)
    finally:
        s.close()


if __name__ == "__main__":
    main()
