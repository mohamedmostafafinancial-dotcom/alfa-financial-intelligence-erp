# Database

- Local development uses SQLite (`backend/alfa_erp.db`), created and seeded by
  `python -m app.seed --reset`.
- The Docker stack uses PostgreSQL 16; the backend seeds it on first start.
- The schema is created from `backend/app/models.py` via SQLAlchemy metadata
  (`Base.metadata.create_all`). There is no hand-written DDL to keep in sync.
- Money is stored as integer halalas (see `Money` in `backend/app/db.py`).
