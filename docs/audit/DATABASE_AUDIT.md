# Database Audit
- PostgreSQL 16.2 run: several p2 `String(n)` columns overflowed on real data. Widened in v2.1.0.
- A SQL_ASCII cluster failed on Arabic text. The database must be created with UTF8.
- Posting-guard triggers: SQLite triggers exist; PG guard functions are installed by `security3.install_db_guards` (tested on the local PG).
- p3 tables carry `tenant`; RLS is optional via `tenancy.install_pg_rls`.
- No ZATCA or production PostgreSQL claim: tested on a single local PG 16.2 only.

> v2.2.0: superseded by the full audit in [V2_2_AUDIT_REPORT.md](../V2_2_AUDIT_REPORT.md).
