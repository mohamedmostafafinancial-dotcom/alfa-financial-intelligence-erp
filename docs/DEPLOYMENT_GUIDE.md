# Deployment Guide (v2.2.0)

## Local development (SQLite)
```
cd backend && pip install -r requirements.txt
ALFA_DEMO_PASSWORD=<choose one> python -m app.seed --reset
uvicorn app.main:app --port 8000
cd ../frontend && npm ci && API_INTERNAL_URL=http://localhost:8000 npm run dev
```

## PostgreSQL
```
export DATABASE_URL=postgresql+psycopg2://USER:PASSWORD@HOST:5432/alfa_erp
export ALFA_ENV=production SECRET_KEY=<32+ random characters> ALFA_ADMIN_PASSWORD=<choose one>
python -m app.migrate_cli      # creates tables, records migrations 001-003, creates admin if ALFA_ADMIN_PASSWORD is set
uvicorn app.main:app --host 0.0.0.0 --port 8000
curl localhost:8000/api/health
```
Pool size: `ALFA_DB_POOL_SIZE`, `ALFA_DB_MAX_OVERFLOW`. Seeding the fictional demonstration company on a database is optional: `ALFA_DEMO_PASSWORD=... python -m app.seed`.

## Docker
Copy `.env.example` to `.env`, set `POSTGRES_PASSWORD` and `ALFA_SECRET_KEY` (and `ALFA_SEED=1` plus `ALFA_DEMO_PASSWORD` for demo data), then `docker compose up --build`. Services have health checks (db, backend `/api/health`). **This compose setup was not built or run in the build sandbox (no Docker there).** Treat it as untested until you run it.

## Backup and restore (PostgreSQL)
Backup: `app.p3.security3.pg_backup(url, dir)` runs `pg_dump -Fc` and returns a SHA-256. Restore check: `pg_verify_restore(dump, scratch_url)` restores into a scratch database and returns row counts. Tested against PostgreSQL 16.2. SQLite: copy the database file while the app is stopped.

## Demo environment (separate databases)
```
ALFA_DEMO_ENV=1 python -m app.p4.demo --dir ./demo_data
```
Creates five SQLite files (Manufacturing, Contracting, Trading, Logistics, Catering), each labelled "DEMO DATA – NOT REAL COMPANY FINANCIAL INFORMATION". For PostgreSQL set `DEMO_DATABASE_URL=postgresql://.../alfa_demo`; databases `alfa_demo_<company>` must exist. The generator refuses to run against `DATABASE_URL`. To browse a demo company, start the API with `DATABASE_URL` pointing at one demo database.

## Production checklist
Verify tax rates in the rate register. Resolve the opening VAT item. Set the secret, CORS origins and passwords. Terminate TLS in front of the app. Schedule backups and restore checks. Review SECURITY_GUIDE.md. ZATCA integration is simulated only and not certified.
