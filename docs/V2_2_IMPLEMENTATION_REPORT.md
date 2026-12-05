# V2.2.0 Implementation Report

Status wording follows the evidence. "Done" means built and exercised by a test or a run listed in TEST_REPORT.md. Anything not exercised is listed under Not done or not verified.

## Done
- **Unified posting service** (`backend/app/p4/posting.py`, `POST /api/p4/posting`): balance validation, idempotency by source and source reference (a duplicate is rejected with 400), period lock, approval above `ALFA_AUTO_POST_LIMIT` (default SAR 50,000) with segregation of duties, reversal entries, trace, FX conversion at a given rate, payroll and production-order journals. Used by the new payroll and production endpoints and by the posting API.
- **Twelve module workspaces** in the frontend (`/m/{module}`): dashboard, resource tables with search, create forms with required/number/date/select validation, per-row actions (prepare, review, approve, close, verify...), calculators with result views and methodology notes, audit trail tab, Excel/PDF export. Forms are generated from the backend registry, so every control calls a real endpoint. Modules: audit, costing, tax, control, FP&A, CFO, IFRS, valuation, advisory, group, treasury, data warehouse.
- **RBAC**: ten roles, permissions `p4.<module>.view|edit|approve` enforced by the API (403 tested). The UI hides modules the role cannot view and hides edit/approve controls it cannot use.
- **Reporting center**: 25 reports, Arabic and English, JSON preview and PDF / Excel / Word export (`/report-center`).
- **Demo environment**: `python -m app.p4.demo` builds five fictional companies, each in its own database, labelled "DEMO DATA – NOT REAL COMPANY FINANCIAL INFORMATION". It refuses to run without `ALFA_DEMO_ENV=1` and refuses the working database.
- **Audit trail**: every create/action through the module API writes to the hash-chained audit log; the chain verifies in tests.
- **Integrity checks** (`/api/p4/integrity`): debits = credits, each entry balances, assets = liabilities + equity, trial balance sums to zero, KPI assets reconcile to the ledger.
- **VAT reconciliation by layer** (`/api/p4/vat-reconciliation`).
- **Fixes to v2.1.0 gaps**: treasury current debt from maturities, WHT output shows UNVERIFIED status, PostgreSQL backup URL handling, seed reset on PostgreSQL, CORS and secret handling, demo password removed from source and UI.
- **PostgreSQL**: full suite run on PostgreSQL 16.2 including backup and restore into a scratch database. A production-mode server (`ALFA_ENV=production`) was started against PostgreSQL, migrations applied twice (idempotent), login and `/api/p4/modules` checked.

## Not done or not verified
- **Docker was not run.** Docker is not available in the build sandbox. The Dockerfile and compose file were updated and reviewed but never built. The same start sequence was run by hand with uvicorn against PostgreSQL instead.
- **Opening VAT difference is still open** (SAR 110,869.58 output side, 173,478.27 input side). It needs a decision on the opening documents; it is reported, not adjusted.
- **Posting coverage.** Only the new endpoints go through the unified posting service. Older flows (AR/AP documents, payments, IFRS group-ledger journals) keep their existing posting paths, which already enforce balance, period locks and audit logging but not the idempotency key or FX step.
- **Word export** exists for the reporting center only. Module tables export to Excel and PDF.
- **Arabic labels**: module names, tabs, dashboards and most buttons are Arabic. Some field labels and calculator notices are English only (fields defined without an Arabic label fall back to English).
- **Frontend inspection.** Login, audit, tax (WHT calculator run), costing and IFRS dashboards, and the report center were opened in headless Chrome in Arabic and English and checked by eye. The other module pages use the same component but were not each inspected. No browser-driven end-to-end test suite exists; the frontend has 14 unit tests for validation and helpers.
- **IFRS tests** cover calculation mechanics with hand-worked expected values (IFRS 16, IFRS 9 EIR and ECL matrix, IAS 2, 7, 10, 16, 21) plus the existing p2/p3 engine tests. IFRS 3, IFRS 15 and IAS 36/37/12 do not have new hand-worked cases in this release. This is not a claim of IFRS compliance.
- **Concurrency** (two writers posting at once) was not tested beyond the database's own constraints.
- **Report reconciliation**: the integrity checks reconcile ledger totals. The 25 reports were each run and exported, but only the statements covered by those checks were reconciled to the ledger.
- **ZATCA**: simulated only. No sandbox or production connection, no certification. Rates and thresholds stay UNVERIFIED until a person verifies them in the rate register.

## Production readiness
This release is **not** declared production ready. It is a tested demonstration and development build. Before any real use: verify tax rates, resolve the opening VAT item, run the container build, add monitoring and backups to your environment, and review security settings.
