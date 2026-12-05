# Deployment Guide
- Python 3.12, `pip install -r backend/requirements.txt`.
- Set `SECRET_KEY` (long random value), `DATABASE_URL`.
- PostgreSQL: create the database with `ENCODING 'UTF8'`; tested on a local 16.2 only. Run the suite with `TEST_DATABASE_URL=postgresql://...`.
- Backups: SQLite file copy or `security3.pg_backup` (needs pg_dump matching server version).
- Warehouse refresh: schedule `dw.refresh_if_stale` with cron.
