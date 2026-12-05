import os
import warnings
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import BigInteger, create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.types import TypeDecorator

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./alfa_erp.db")

_kwargs = {}
if DATABASE_URL.startswith("sqlite"):
    _kwargs["connect_args"] = {"check_same_thread": False}

else:
    # PostgreSQL connection pool (v2.2.0): sized by environment, with liveness checks before reuse
    _kwargs.update(pool_size=int(os.getenv("ALFA_DB_POOL_SIZE", "10")), max_overflow=int(os.getenv("ALFA_DB_MAX_OVERFLOW", "10")),
                   pool_pre_ping=True, pool_recycle=1800)

engine = create_engine(DATABASE_URL, future=True, **_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
Base = declarative_base()

if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):  # pragma: no cover
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()


class Money(TypeDecorator):
    """Exact money: stored as integer halalas, exposed as Decimal (2 dp).

    Integer storage keeps SUM() exact in SQL, so debits and credits reconcile to the halala.
    """
    impl = BigInteger
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return int((Decimal(str(value)) * 100).to_integral_value(rounding=ROUND_HALF_UP))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return (Decimal(int(value)) / 100).quantize(Decimal("0.01"))


def get_session():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


def make_engine_session(url: str):
    """Build an isolated engine+sessionmaker (used by tests)."""
    kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    eng = create_engine(url, future=True, **kw)
    return eng, sessionmaker(bind=eng, autoflush=False, expire_on_commit=False, future=True)
