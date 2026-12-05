# Test Report v2.1.0
Executed 2026-12-05 in a sandbox (Python 3.10 venv, pytest).
| Backend | Result |
|---|---|
| SQLite (default) | 121 passed, 1 skipped (the PostgreSQL-only backup test) |
| PostgreSQL 16.2 (local, UTF8, via pgserver) | 121 passed, 1 skipped (the Phase 2 SQLite-only backup test) |
New tests: p3 engines and DB behaviour (44), p3 API/RBAC/export (4: all 12 advisory reports x PDF/XLSX/DOCX x AR/EN return valid files), PostgreSQL pg_dump/pg_restore round trip (1, PG only).
Not tested / not claimed: ZATCA live connection or certification; production PostgreSQL; PostgreSQL RLS is installed by a helper but only exercised through the p3 tenancy tests where noted; visual layout of the exported PDFs/Word files was not inspected; frontend tests/build for new modules were not run (no new frontend pages); `app.validate` was not re-run after the changes. No screenshots were added.
Ledger finding carried over: VAT subledger vs GL differences on the seed (see docs/audit/FINANCIAL_LOGIC_AUDIT.md).
