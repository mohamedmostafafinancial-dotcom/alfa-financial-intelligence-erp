# Security Guide (v2.2.0)

## Roles and permissions
Ten roles. Permissions are named `p4.<module>.view|edit|approve` and checked on the server for every request. The UI hides controls for convenience only. V = view, E = edit, A = approve.

| Role | audit | costing | tax | control | fpa | cfo | ifrs | valuation | advisory | group | treasury | dw | posting | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| SYSTEM_ADMIN (Super Administrator) | VE | VE | VE | VE | VE | V | VE | VE | VE | VE | VE | VEA | V | V |
| FINANCE_MANAGER (Finance Manager) | VEA | VEA | VEA | VEA | VEA | V | VEA | VEA | VEA | VEA | VEA | VE | VEA | V |
| CHIEF_ACCOUNTANT (Chief Accountant) | V | VEA | VEA | VEA | V | V | VE | V | V | VE | V | V | VEA | V |
| ACCOUNTANT (Accountant) | - | V | V | VE | - | V | V | - | - | - | - | - | VE | V |
| INTERNAL_AUDITOR (Auditor) | VEA | V | V | V | V | V | VA | V | V | V | V | V | V | V |
| COST_CONTROLLER (Cost Accountant) | - | VE | - | - | VE | V | - | - | - | - | - | - | - | V |
| TREASURY_OFFICER (Treasury Officer) | - | - | - | VE | - | V | - | - | - | V | VE | - | - | V |
| TAX_SPECIALIST (Tax Specialist) | - | - | VE | - | - | V | V | - | - | - | - | - | - | V |
| FINANCIAL_ANALYST (Financial Analyst) | - | V | - | - | VE | V | V | VE | VE | V | V | V | - | V |
| EXECUTIVE (Read-Only Executive) | V | V | V | V | VA | V | V | V | V | V | V | V | - | V |

Older endpoints (Phase 1 to 3) keep their original permission names, extended so the three new roles can sign in and export.

## Secrets and configuration
- `SECRET_KEY` must be set, 32 characters or more, when `ALFA_ENV=production`. The application refuses to start otherwise.
- No password is stored in source. Demo users get their password from `ALFA_DEMO_PASSWORD` at seed time (a legacy non-production default exists so tests run). `python -m app.migrate_cli` creates an `admin` user only when `ALFA_ADMIN_PASSWORD` is set.
- `docker-compose.yml` requires `POSTGRES_PASSWORD` and `ALFA_SECRET_KEY`; there are no defaults.
- CORS origins come from `ALFA_CORS_ORIGINS`.

## Controls
JWT sessions with revocation, TOTP MFA, login lockout and rate limiting (Phase 2). Maker-checker and segregation of duties (posting approval needs a different user). Hash-chained audit log; every module create/action is recorded and the chain is verified in tests. Optional Fernet encryption for stored secrets (key from the environment).

## Known gaps
No penetration test has been done. `pg_dump` receives the database URL as an argument, so a password in the URL is visible in the process list on that host; use a `.pgpass` file or the PG environment variables in production. Tax rates and ZATCA are not verified or certified.
