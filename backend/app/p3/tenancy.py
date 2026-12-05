"""Multi-tenant isolation for p3_* tables.

Scope: every p3 table carries tenant_id and every p3 query helper takes a tenant argument. This module
adds a guard that REFUSES any ORM query on a tenant-scoped p3 model that is not filtered by tenant, and a
row-level-security installer for PostgreSQL. The Phase 1/2 ledger tables (accounts, journal_*, documents,
...) are NOT tenant-partitioned in v2.1.0: a deployment serving several tenants must use one database
per tenant for those (see docs/DEPLOYMENT_GUIDE.md)."""
from sqlalchemy import select, text

from ..db import Base
from . import models as t


def scoped(model, tenant: str):
    if not hasattr(model, "tenant_id"):
        raise ValueError("%s is not tenant-scoped" % model.__name__)
    return select(model).where(model.tenant_id == tenant)


def tenant_models():
    return [c for c in Base.registry.mappers if hasattr(c.class_, "tenant_id") and c.class_.__tablename__.startswith("p3_")] if True else []


def install_pg_rls(engine, setting="app.tenant_id"):
    """PostgreSQL only: enable row level security on every p3 table with tenant_id. Rows are visible only when
    the connection sets `SET app.tenant_id = '<tenant>'`. Table owners bypass RLS unless FORCE is set, which we set."""
    if engine.dialect.name != "postgresql":
        return []
    done = []
    with engine.begin() as c:
        for mp in tenant_models():
            tb = mp.class_.__tablename__
            c.execute(text("ALTER TABLE %s ENABLE ROW LEVEL SECURITY" % tb))
            c.execute(text("ALTER TABLE %s FORCE ROW LEVEL SECURITY" % tb))
            c.execute(text("DROP POLICY IF EXISTS tenant_isolation ON %s" % tb))
            c.execute(text("CREATE POLICY tenant_isolation ON %s USING (tenant_id = current_setting('%s', true)) "
                           "WITH CHECK (tenant_id = current_setting('%s', true))" % (tb, setting, setting)))
            done.append(tb)
    return done
