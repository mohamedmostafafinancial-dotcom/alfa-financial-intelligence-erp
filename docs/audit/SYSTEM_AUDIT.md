# System Audit (Phase 0, v2.0.0 baseline)
Stack: Python 3 / FastAPI / SQLAlchemy backend, React + Vite frontend, SQLite default. Money is stored as integer halalas. Posted journals are protected by an ORM guard; the audit log is a hash chain (`accounting.audit`, `verify_audit_chain`). Phase 2 added enterprise reports, modeling, approvals, MFA, sessions and migrations under `/api/p2`.
Method: read the code, ran the v2.0.0 test suite on SQLite, then ran the same suite against a local PostgreSQL 16.2. Findings are in the other audit files.
Result: v2.0.0 was not PostgreSQL-ready (column overflows, SQL_ASCII failure). Those were fixed in v2.1.0 by widening columns and documenting UTF8.
All demo data is fictional.

> v2.2.0: superseded by the full audit in [V2_2_AUDIT_REPORT.md](../V2_2_AUDIT_REPORT.md).
