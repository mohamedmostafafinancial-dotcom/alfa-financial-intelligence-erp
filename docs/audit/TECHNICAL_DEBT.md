# Technical Debt
1. Hardcoded WHT rates and a 0.025 zakat rate in `p2/compliance.py` (not changed, to keep backward compatibility; v2.1.0 adds an effective-dated, user-verified rate table in `p3/tax.py` instead).
2. Default `SECRET_KEY` is short (JWT HMAC length warning). Set a long random value in production.
3. Backup was SQLite-only. v2.1.0 adds `pg_backup` / `pg_verify_restore` using pg_dump/pg_restore.
4. Tenant isolation covers the new p3 tables only (tenant column plus optional PostgreSQL RLS). p1/p2 tables are not tenant-scoped.
5. Warehouse facts are not per legal entity (scope "ALFA"), so per-company vs consolidated warehouse reporting is incomplete.
6. Scheduled warehouse refresh is a CLI/cron function (`refresh_if_stale`), not a daemon.

> v2.2.0: superseded by the full audit in [V2_2_AUDIT_REPORT.md](../V2_2_AUDIT_REPORT.md).
