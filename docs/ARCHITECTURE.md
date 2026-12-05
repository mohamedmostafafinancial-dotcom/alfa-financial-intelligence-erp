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
