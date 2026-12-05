# Test Report v2.2.0

Run date: 5 December 2026, in the build sandbox (Python 3.10, Node 22). Commands and results are copied from the actual runs.

| Suite | Command | Result |
|---|---|---|
| Backend, SQLite | `cd backend && python -m pytest -q` | 165 passed, 1 skipped |
| Backend, PostgreSQL 16.2 | `TEST_DATABASE_URL=postgresql+psycopg2://... PG_BIN_DIR=... python -m pytest -q` | 165 passed, 1 skipped |
| Frontend unit | `cd frontend && npm test` | 14 passed (2 files) |
| Frontend build | `npm run build` | compiled, 12 routes |

The one skip on both is `tests/test_p2.py` backup helper, which is SQLite-only by design. On PostgreSQL `tests/test_p3_pg_backup.py` runs (pg_dump, restore into a scratch database, row counts compared).

Baseline before v2.2.0: 121 passed, 1 skipped. New in v2.2.0: 44 tests.

## What the new tests cover
- `test_p4_api.py`: 12 modules load; RBAC matrix returns 403 as expected; form validation (400); search; audit trail and hash chain; materiality, IAS 2, IFRS 9 stage, IAS 21, IAS 10, IAS 7, DCF (hand-computed 173.55 / 826.45 / 1,000), CAPM (11.2%), IPC, WHT with UNVERIFIED flag; integrity checks on the seed; VAT reconciliation reports the opening item; 25 reports run and export to xlsx/pdf/docx in Arabic and English; unified posting (balanced entry, duplicate rejected, unbalanced rejected, approval above the limit, accountant cannot approve, finance manager can, trace, reversal); treasury current-debt basis.
- `test_p4_ifrs_cases.py`: IFRS 16 lease (248,685.20), EIR, ECL matrix, IAS 16 revaluation, IAS 2 NRV, IAS 21, IAS 10, IAS 7. Expected values were worked out by hand.
- `test_p4_demo.py`: five separate demo databases, balanced, labelled, working database untouched, refusal rules.
- `frontend/tests/p4.test.ts`: validation, payload building, result flattening, CSV, Arabic key labels.

## Deployment checks (manual, on PostgreSQL 16.2)
Production-mode uvicorn started with a generated 40-character secret; `python -m app.migrate_cli` applied migrations 001 to 003 and a second run applied none; `/api/health` returned 200; login with the generated admin password worked and a wrong password returned 401; `/api/p4/modules` listed 12 modules; `/api/p4/integrity` ran on an empty database.

## Not run
Docker build and compose (Docker unavailable). Browser end-to-end suite. Load and concurrency tests.
