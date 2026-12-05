"""Migration 002 body: create all p3_* and dw_* tables, install DB guards, add p3 accounts."""
from sqlalchemy import select

from ..db import Base, engine
from . import models as t  # noqa: F401 - registers tables


def m002(session):
    """Used by app.p2.migrate.MIGRATIONS (which records the version)."""
    Base.metadata.create_all(engine)
    from . import security3
    security3.install_db_guards(engine)
    ensure_accounts(session)


P3_ACCOUNTS = {
    "3192": ("Revaluation Surplus (OCI)", "فائض إعادة التقييم", "EQUITY", "reserve", "C"),
    "7193": ("Revaluation Reversal Gain", "ربح عكس خسارة إعادة التقييم", "OTHER_INCOME", "other_income", "C"),
    "6196": ("Revaluation Loss", "خسارة إعادة التقييم", "OPEX", "impairment", "D"),
}


def ensure_accounts(session):
    from .. import models as m
    for code, (en, ar, typ, sub, side) in P3_ACCOUNTS.items():
        if not session.execute(select(m.Account).where(m.Account.code == code)).scalars().first():
            session.add(m.Account(code=code, name_en=en, name_ar=ar, type=typ, subtype=sub, normal_side=side))
    session.flush()
