# ALFA Financial Intelligence & ERP

نظام متكامل للذكاء المالي والتخطيط المحاسبي — مشروع توضيحي كامل ببيانات وهمية

A complete, runnable financial-intelligence and ERP demonstration built for the fictional
**ALFA Integrated Services Company** (Saudi Arabia, SAR, fiscal year 2025).

> **Disclaimer.** Every company, person, bank, balance and transaction in this repository is
> fictional demonstration data. No real company data, no secrets. The "AI Financial Advisor" is a
> deterministic rule-based assistant - no generative model. No ZATCA integration exists or is
> claimed; the VAT return and Zakat working paper are demonstrations only.

## v2.2.0 - Enterprise Integration & Professional User Experience

Twelve module workspaces (audit, costing, tax, financial control, FP&A, CFO, IFRS, valuation, advisory, group, treasury, data warehouse) in the web UI, a unified posting service, ten server-enforced roles, a 25-report Reporting Center (Arabic/English, PDF/Excel/Word) and a separate five-company demo environment. Read `docs/V2_2_IMPLEMENTATION_REPORT.md` first: it lists what is done and, just as important, what is not (Docker untested, ZATCA simulated only, tax rates unverified, an open opening-VAT item). This is **not** declared production ready.

Quick start: see `docs/DEPLOYMENT_GUIDE.md`. Passwords are never in the repo: set `ALFA_DEMO_PASSWORD` before seeding.

## Phase 2 - Enterprise Upgrade (v2.0.0)

Phase 2 turns the single-company demo into a multi-entity enterprise platform. All Phase 1
features and the exact FY2025 figures are preserved unchanged (regression tests assert them).

- **Multi-company group** - parent plus 4 fictional subsidiaries (Saudi, Egypt, UAE), group
  chart of accounts, per-entity trial balances, FY2025 consolidation with eliminations and
  non-controlling interest, intercompany reconciliation (IC-002 carries a deliberate 5,000 SAR
  difference to demonstrate the exception view).
- **Multi-currency / IAS 21** - SAR, EGP, USD, AED with fictional configurable FX rates;
  closing-rate balance-sheet and average-rate income-statement translation.
- **Advanced IFRS engine** - IFRS 15, IFRS 16, IAS 16 (cost model), IAS 36, IAS 12, IAS 37;
  FY2026 journals in the separate group ledger.
- **Financial modeling center** - editable assumptions, 5-year 3-statement projection, DCF,
  scenarios, sensitivity tables, seeded reproducible Monte Carlo.
- **Corporate finance, advanced contracting, catering / Hajj & Umrah control, advanced
  treasury** (13-week forecast, facilities, covenants, stress test).
- **Saudi compliance** - VAT return and reconciliation, Zakat base, WHT, GOSI, Saudization,
  ZATCA e-invoicing **readiness only** - no live ZATCA connection exists or is claimed.
- **CFO intelligence** - 9 new intents on top of the Phase 1 rule-based assistant.
- **Enterprise security** - TOTP MFA, session revocation, lockout, rate limiting,
  segregation-of-duties matrix, approval workflows, backup/verify utility.
- **Professional reporting** - 51-report registry; every report exports to Excel and PDF in
  Arabic and English. New screens: Enterprise Reports (10 module tabs), Modeling Center,
  Security.
- **API** - versioned router at `/api/p2`, versioned migrations (`p2_schema_migrations`,
  35 new tables, reference SQL in `backend/migrations/001_phase2_schema.sql`).

Known limitations: consolidation covers FY2025 only; IAS 16 cost model only; Monte Carlo is
seeded for reproducibility; Docker/PostgreSQL untested (SQLite verified); FX rates are fictional.

See `docs/ARCHITECTURE.md`, `docs/DATABASE.md`, `docs/API.md`, `docs/USER_MANUAL.md`,
`CHANGELOG.md`, and screenshots in `docs/screenshots/`.

## Features

- **Double-entry accounting engine** - balanced-entry validation, draft → submit → approve → post
  workflow with an approval matrix, segregation of duties, reversal entries (no deletes),
  period locking, and a tamper-evident hash-chained audit log.
- **179-account bilingual chart of accounts** (Arabic/English) with 7 cost centers, typed by
  statement section.
- **Exact FY2025 dataset** - every figure below is produced by ~1,000 real posted transactions,
  not hard-coded in reports: revenue 12.0M, direct costs 8.1M, opex 2.4M, EBITDA 1.5M,
  depreciation 300k, EBIT 1.2M, finance costs 250k, profit before zakat 950k, zakat 50k,
  **net profit 900k**; cash 850k, AR 2.4M, inventory 650k, net PP&E 2.1M, **total assets 6.2M**;
  AP 1.45M, net VAT payable 180k, loans 1.32M, equity 2.9M. Cash flow: opening 500k,
  operating +900k, investing -450k, financing -100k, closing 850k.
- **Subledgers** - AR (invoices, credit notes, receipts, aging), AP (bills, debit notes, payment
  runs, aging), fixed assets (register, straight-line/declining-balance depreciation, disposals),
  inventory (valuation and movements), payroll, loans and bank facilities, bank statement
  reconciliation (415/415 lines matched).
- **Budgeting** - FY2025 budget vs actual, and three FY2026 scenarios (Base / Optimistic /
  Pessimistic) with stored assumptions.
- **Treasury** - 13-week cash-flow forecast from open-document due dates plus recurring payroll,
  loan installments and the quarterly VAT settlement, with liquidity warnings against a 300k SAR
  policy floor. The FY2025 data includes a revolving Murabaha working-capital facility drawn
  1.45M and fully repaid inside the year.
- **8 financial statements** plus **34 operational reports** (42 in total), each exportable to
  **Excel and PDF** (PDF renders shaped Arabic via embedded Noto fonts).
- **KPI dashboard** - 18 KPIs, each with value, formula, FY2024 comparative (labelled
  demonstration input), variance, trend indicator and a bilingual explanation.
- **Rule-based CFO assistant** - answers profit/margin/cash/DSO/VAT/zakat/loan/scenario questions
  with figures computed live from the posted ledger, in Arabic and English.
- **RBAC** - 7 roles (system admin, finance manager, chief accountant, accountant, cost
  controller, internal auditor, executive) enforced on the API; JWT auth.
- **12 automated reconciliation tests** - trial balance, balance-sheet equation, AR/AP subledger
  vs GL, VAT, bank, inventory, fixed assets, P&L vs retained earnings, cash movement, payroll,
  zakat - all runnable from the CLI, pytest and the API.

## Screenshots

| Login | Dashboard | Reports |
|---|---|---|
| ![Login](docs/screenshots/login.png) | ![Dashboard](docs/screenshots/dashboard.png) | ![Income statement](docs/screenshots/reports.png) |

## Tech stack

| Layer | Tech |
| --- | --- |
| Frontend | Next.js 14, TypeScript, Tailwind CSS, Recharts (Arabic RTL default, English toggle) |
| Backend | FastAPI, SQLAlchemy 2, Pydantic, JWT, bcrypt |
| Database | PostgreSQL (Docker) / SQLite (local default) |
| Reporting | pandas, openpyxl (Excel), reportlab + arabic-reshaper + python-bidi (Arabic PDF) |
| Tests | pytest (backend, 20 tests), vitest (frontend) |
| Ops | Docker, docker-compose, GitHub Actions CI |

## Quick start (local, no Docker)

```bash
# backend
cd backend
pip install -r requirements.txt
python -m app.seed --reset      # builds and seeds the FY2025 database (SQLite)
python -m app.validate          # runs the 12 reconciliations
uvicorn app.main:app --reload   # API on http://localhost:8000 (docs at /docs)

# frontend
cd frontend
npm install
npm run dev                     # http://localhost:3000 (proxies /backend/* to the API)
```

## Quick start (Docker)

```bash
docker compose up --build
# frontend http://localhost:3000, API http://localhost:8000
# backend seeds PostgreSQL automatically on first start
```

## Demo credentials

All users share the demo password **`Demo@2025!`** (documented here only, per project policy):

| Username | Role |
| --- | --- |
| system.admin | SYSTEM_ADMIN |
| finance.manager | FINANCE_MANAGER |
| chief.accountant | CHIEF_ACCOUNTANT |
| accountant | ACCOUNTANT |
| cost.controller | COST_CONTROLLER |
| internal.auditor | INTERNAL_AUDITOR |
| executive | EXECUTIVE |

## Project layout

```
backend/app/       accounting engine, seed, reports, KPIs, forecast, advisor, exports, API
backend/tests/     pytest suite (engine, dataset figures, reconciliations, API/RBAC)
frontend/          Next.js app (dashboard, reports, journal, advisor)
database/          schema notes
migrations/        alembic environment notes
docs/              DATASET.md (how the dataset was built), ARCHITECTURE.md
sample_data/       FY2024 comparatives CSV (labelled demonstration input)
reports/           sample Excel/PDF exports generated from the seeded data
.github/workflows/ CI: seed + reconcile + pytest + frontend build
```

## API overview

JWT login at `POST /api/auth/login`, then: `GET /api/reports`, `GET /api/reports/{key}`,
`.../export.xlsx`, `.../export.pdf`, `GET /api/kpis`, `GET /api/journal`,
`POST /api/journal` + `/submit` `/approve` `/reject` `/post` `/reverse`, `GET /api/forecast/13-week`,
`GET /api/scenarios`, `POST /api/advisor`, `GET /api/validate`, `GET /api/audit`.
Interactive docs at `/docs` on the running backend.

## Testing

```bash
cd backend && python -m pytest tests/ -q     # 20 tests
cd frontend && npx vitest run                # 4 tests
python -m app.validate                       # 12/12 reconciliations
```

## Known limitations

- The VAT return and Zakat working paper are demonstrations, not filings; no ZATCA/Fatoora
  integration exists.
- FY2024 comparatives are labelled demonstration inputs, not derived history.
- Depreciation of the seed's plug asset and the Q4 zero-rated/exempt VAT treatment are
  documented transparently in `docs/DATASET.md`.
- The 13-week forecast is a deterministic bucket model, not a statistical forecast.
- SQLite is for local runs; use the Docker PostgreSQL stack for anything concurrent.


## v2.1.0 – Professional Financial Control, Audit & Intelligence Upgrade
Adds `backend/app/p3/` (audit engagements, costing, tax/ZATCA workflow, bank/AR/AP/inventory control, FP&A, KPI health score, IFRS 3, valuation, security hardening, tenancy, data warehouse) and 12 advisory reports exported to PDF/Excel/Word in Arabic and English. See `docs/audit/` for the Phase 0 audit, `docs/TEST_REPORT.md` for executed results and `docs/ACCOUNTING_METHODOLOGY.md` for limits.
**Honest status:** ZATCA is a local workflow plus sandbox stub only: no live connection, no certification. PostgreSQL was tested on a local 16.2 instance, not production. Tax rates are UNVERIFIED defaults. Frontend coverage of the new modules is limited (API-first release). All data is fictional.
