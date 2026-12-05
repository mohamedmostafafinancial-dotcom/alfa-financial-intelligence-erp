# Migrations

The demonstration ships a single schema version; tables are created with SQLAlchemy
`create_all` at seed time. Alembic is pinned in `backend/requirements.txt` for projects that
grow beyond the demo: initialize with `alembic init` against `backend/app/db.py` and autogenerate
from `app.models.Base.metadata`. Keeping the demo on `create_all` is a deliberate simplification
(documented in README -> Known limitations).
