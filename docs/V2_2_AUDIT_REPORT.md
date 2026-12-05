# V2.2.0 Audit Report (Phase 0)

Scope: the repository as released at v2.1.0 (commit dedbb61), audited before any v2.2.0 change. Everything is fictional demonstration data. Baseline test run before changes: 121 passed, 1 skipped (SQLite).

## 1. Existing functional modules
Phase 1 ledger, AR/AP, projects, assets, inventory, budgets, KPIs, rule-based advisor. Phase 2 group consolidation, IAS 21 FX, IFRS 15/16/9/16/36/12/37 engines, modeling, treasury, security (MFA, sessions), 51-report registry. Phase 3 (v2.1.0) engines for audit, costing, tax/ZATCA readiness, bank reconciliation, FP&A, valuation, warehouse/ETL, KPI pack. The calculation engines are tested; the Phase 3 module APIs were thin.

## 2. Incomplete backend functionality
- Phase 3 exposed about 8 endpoints for 12 modules; most engines had no create/edit/approve API.
- No unified posting service. Each module called `create_entry` its own way. No idempotency key, no auto-post/approval threshold, no FX conversion at posting.
- Only 7 of the required 10 roles existed (TREASURY_OFFICER, TAX_SPECIALIST, FINANCIAL_ANALYST were missing).
- Payroll and production-order postings did not exist.
- ZATCA client is a stub. XML/QR validators exist and are local rule checks only.

## 3. Missing frontend pages
No pages for the Phase 3 modules (audit, costing, tax, control, FP&A, IFRS, valuation, group, treasury, warehouse). Pages existed only for reports, enterprise reports, modeling, journal, advisor, security and login.

## 4. Broken or disconnected APIs
- Warehouse view export failed when views were not built (now a 400 with a clear message).
- `pg_backup` / `pg_verify_restore` failed with SQLAlchemy-style URLs (`postgresql+psycopg2://`), which is the form used in docker-compose. Fixed in v2.2.0 (found by running the backup test against real PostgreSQL).
- `seed --reset` could not drop tables on PostgreSQL once later-phase tables with foreign keys existed (fixed by registering all models before `drop_all`).

## 5. Financial calculation risks
- **VAT subledger vs GL "mismatch" (v2.1.0 report).** Mostly a flawed comparison: cumulative document VAT was compared with the closing GL balance, ignoring settlements and opening balances. v2.2.0 `p4/vat.py` separates the layers. FY2025 activity reconciles exactly: output VAT 1,800,000.00, input VAT 1,144,477.50, difference 0.00 for both. **A real opening-data item remains and is reported as open, not hidden:** opening documents carry output VAT 260,869.58 against 150,000 in the opening journal (difference 110,869.58), and input VAT 173,478.27 against 0 in the opening journal.
- KPI "total assets" netted VAT input against VAT output (200,550). Ledger assets are 6,400,550. The integrity check now adds VAT input back and compares like with like.
- Treasury `metrics()` treated a flat 20% of debt as current and carried a dead placeholder calculation. v2.2.0 derives the current portion from facility maturities (the 20% rule remains only as a labelled fallback when no facility schedule exists). DSCR still uses cash flow available for debt service = 70% of EBITDA, now labelled as an assumption in the output.
- Tax, WHT and zakat rates are seeded defaults that nobody has verified. They stay UNVERIFIED and the WHT calculator now says so in its output.

## 6. Database limitations
SQLite by default; PostgreSQL supported but the v2.1.0 suite was not run against a live server in the delivered report. No connection pool settings. No migration for the new tables (added: migration 003 and `python -m app.migrate_cli`). Money is stored as integer halalas (kept).

## 7. Security vulnerabilities
- CORS was `*`. Now environment driven (`ALFA_CORS_ORIGINS`).
- Default SECRET_KEY was a development string. Production mode (`ALFA_ENV=production`) now refuses it and anything shorter than 32 characters.
- The demo password appeared as a literal in the seed, README, user manual, login page and tests. It is now set through `ALFA_DEMO_PASSWORD`. The legacy literal remains only as the non-production seed default so existing tests run, and it is no longer printed in the UI or README.
- docker-compose carried a literal database password and secret key. Both are now required environment variables with no default.
- No secrets found otherwise. Demo data is fictional.

## 8. Regression risks
Posting, treasury and role changes touch shared code. Mitigation: the 121 v2.1.0 tests are kept unchanged and still pass; the FY2025 figures (net profit 900,000; assets 6,400,550) are asserted by the integrity checks.

## 9. Implementation roadmap (and what v2.2.0 delivered)
Delivered: this audit; unified posting service; 3 new roles with a server-side permission matrix; registry-driven API for 12 modules; generic frontend workspace for each module; reporting center (25 reports, AR/EN, PDF/Excel/Word); separate demo environment (5 fictional companies); VAT reconciliation by layer; PostgreSQL run of the full suite; deployment files updated. See V2_2_IMPLEMENTATION_REPORT.md for the honest status and the open items.
