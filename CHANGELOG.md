# Changelog

## v2.2.0 - Enterprise Integration & Professional User Experience (fictional demo data)

See docs/V2_2_IMPLEMENTATION_REPORT.md for the honest status, including what is not done.

- **Unified posting service** (`/api/p4/posting`): idempotency, period lock, approval threshold with segregation of duties, reversal, trace, FX conversion, payroll and production-order journals.
- **12 module workspaces** in the frontend, generated from a backend registry (`/api/p4/modules`): forms with validation, search, actions, calculators, audit trail, Excel/PDF export. Reporting Center page with 25 reports (Arabic/English; PDF, Excel, Word).
- **Roles**: 10 roles with server-side permissions `p4.<module>.view|edit|approve`; added TREASURY_OFFICER, TAX_SPECIALIST, FINANCIAL_ANALYST.
- **VAT reconciliation by layer** and **integrity checks**; the v2.1.0 "mismatch" was mostly a flawed comparison. An opening-balance difference remains open.
- **Demo environment**: five fictional companies in separate databases (`python -m app.p4.demo`).
- **Fixes**: treasury current debt from facility maturities (was a flat 20%); WHT result shows UNVERIFIED status; PostgreSQL backup with `postgresql+psycopg2://` URLs; `seed --reset` on PostgreSQL; warehouse export error message; CORS and secret key handling; demo password no longer in source or UI; compose has no default secrets; connection pool settings.
- **Deployment**: `python -m app.migrate_cli` (migration 003), health checks, `.env.example`. Docker not built in the sandbox.
- **Tests**: 165 backend tests pass on SQLite and on PostgreSQL 16.2 (1 SQLite-only skip), 14 frontend unit tests.
- ZATCA remains simulated, tax rates remain UNVERIFIED, not declared production ready.

## v2.0.0 — Phase 2: Enterprise Upgrade (fictional demo data)

All Phase 1 features preserved unchanged (20 regression tests assert the exact FY2025 figures).

- **Multi-company group** — parent + 4 subsidiaries (Saudi, Egypt, UAE), ownership %, group chart of accounts, per-entity trial balance, FY2025 consolidation with eliminations and non-controlling interest, intercompany reconciliation.
- **Multi-currency / IAS 21** — SAR, EGP, USD, AED; fictional configurable FX rates; transaction/translation differences; closing-rate balance-sheet translation and average-rate income-statement translation.
- **Advanced IFRS engine** — IFRS 15 (5-step contract revenue), IFRS 16 (ROU asset + lease liability), IAS 16 (cost model), IAS 36 (impairment), IAS 12 (deferred tax), IAS 37 (provisions); FY2026 journals posted to the separate group ledger.
- **Financial modeling center** — editable assumptions, 5-year 3-statement projection, DCF (EV, equity value), scenario analysis (base/upside/downside), sensitivity tables (growth × WACC), Monte Carlo (seeded, reproducible).
- **Corporate finance** — capex evaluation (NPV, IRR, payback), financing mix, dividend policy, valuation summary.
- **Advanced contracting** — project contracts, progress billing, retention, WIP, milestone revenue.
- **Catering / Hajj & Umrah control** — catering orders with event costing, camp and pilgrim capacity control, per-package profitability.
- **Advanced treasury** — bank accounts, daily liquidity, facility utilization, covenant tracking, 13-week cash-flow forecast, stress test, treasury alerts.
- **Saudi compliance** — VAT return summary and reconciliation (documented opening-balance differences), Zakat base computation, WHT register, GOSI, Saudization, ZATCA e-invoicing **readiness only** (no live connection).
- **CFO intelligence** — 9 Phase 2 intents (liquidity, covenants, FX exposure, Zakat, contracting WIP, catering profitability, runway, DSCR, NCI) with bilingual answers and Phase 1 fallback preserved.
- **Enterprise security** — TOTP MFA, session management with jti revocation, login lockout, rate limiting, segregation-of-duties matrix, approval workflows, backup/verify utility.
- **Professional reporting** — 51-report registry; every report exports to Excel (xlsx) and PDF; Arabic/English titles, columns and labels.
- **API** — new versioned router at `/api/p2`; app version 2.0.0; versioned migrations (`p2_schema_migrations`, 35 new tables).
- **Frontend** — Enterprise Reports page (10 module tabs), Modeling Center, Security page; full Arabic RTL and English LTR.
- **Tests** — 53 new backend tests + 5 frontend tests; 73/73 backend pass.

Known limitations: consolidation covers FY2025 only; IAS 16 cost model only; Monte Carlo is seeded/reproducible; intercompany recon entry IC-002 carries a deliberate 5,000 SAR difference to demonstrate the exception view; Docker/PostgreSQL untested (SQLite verified); FX rates are fictional and configurable; ZATCA integration is readiness-only.


## 2.1.0
- Phase 0 audit docs under docs/audit.
- New: p3 audit, costing, tax, control, FP&A, KPI, IFRS 3, valuation (WACC x terminal growth sensitivity), security, tenancy, data warehouse modules.
- New: `/api/p3` (KPIs, drill-down, 12 advisory reports x PDF/XLSX/DOCX x AR/EN, audit chain, DW refresh) with new permissions.
- Fixed: PostgreSQL column overflows in p2 models; test fixture can run on PostgreSQL (`TEST_DATABASE_URL`).
- Fixed: duplicate-posting check keyed on source, source_ref and date.
- Known gaps: no ZATCA certification/live link; frontend pages for new modules not built; PG tested locally only.
