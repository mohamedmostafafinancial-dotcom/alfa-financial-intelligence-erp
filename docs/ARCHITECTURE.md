# Architecture

- **backend/app/models.py** - SQLAlchemy schema: journal entries/lines, documents (AR/AP),
  payments and allocations, bank accounts and statement lines, fixed assets and depreciation,
  inventory, budgets, scenarios, users, audit log.
- **backend/app/db.py** - engine/session factory; `Money` type stores integer halalas so SQL
  SUM() is exact; `DATABASE_URL` switches SQLite/PostgreSQL.
- **backend/app/accounting.py** - entry validation, workflow (draft/submit/approve/post/reverse),
  approval matrix, segregation of duties, immutability guard, period locks, hash-chained audit
  log, year-end closing.
- **backend/app/coa.py** - 179-account bilingual chart of accounts, 7 cost centers.
- **backend/app/services.py** - posting services for AR/AP documents, receipts/payments,
  payroll, transfers, inventory, depreciation, disposals, recurring entries.
- **backend/app/seed.py + seed_data.py** - the FY2025 event plan and execution.
- **backend/app/ledger.py / reports.py / kpis.py / forecast.py / advisor.py** - read models.
- **backend/app/validate.py** - the 12 reconciliations.
- **backend/app/exports.py** - Excel (openpyxl) and Arabic-shaped PDF (reportlab).
- **backend/app/api.py** - FastAPI surface with JWT + RBAC.
- **frontend/** - Next.js 14 (app router), Tailwind, Recharts; RTL Arabic default with an
  English toggle; `/backend/*` is rewritten to the API.

## Phase 2 (v2.0.0)

Phase 2 layers an enterprise tier on top of the Phase 1 monolith without modifying Phase 1
tables or FY2025 data:

- `app/p2/models.py` - 35 new tables (group ledger, FX, IFRS engines, modeling, corporate
  finance, contracting, catering/Hajj, treasury, compliance, security).
- `app/p2/migrate.py` - versioned migrator; applied versions recorded in
  `p2_schema_migrations`.
- `app/p2/api.py` - all Phase 2 endpoints under `/api/p2`, mounted in `app/api.py`.
- Module engines: `fx.py` (IAS 21), `group.py` (consolidation, eliminations, NCI),
  `ifrs.py` (IFRS 15/16, IAS 16/36/12/37), `modeling.py` (projection, DCF, Monte Carlo),
  `corpfin.py`, `contracting.py`, `catering.py`, `treasury.py`, `compliance.py`,
  `security2.py` (TOTP MFA, sessions, lockout, rate limiting, SoD, approvals, backup),
  `reports.py` (51-report registry), `cfo2.py` (9 intents + Phase 1 fallback).
- Seeds: `seed_group.py`, `compliance_seed.py`, `seed_modules.py` - all fictional.
- Frontend: `app/enterprise/page.tsx` (10 module tabs + xlsx/pdf export),
  `app/modeling/page.tsx`, `app/security/page.tsx`; i18n keys for AR/EN.
- The group ledger is deliberately separate from the Phase 1 FY2025 ledger so consolidation
  and IFRS journals never touch the regression-asserted Phase 1 figures.
