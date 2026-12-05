# Database - Phase 2

Phase 2 adds 35 tables under `app.p2.models`, applied by the versioned migrator
`app/p2/migrate.py` and recorded in `p2_schema_migrations`. Reference SQL (SQLite dialect):
`backend/migrations/001_phase2_schema.sql`.

## Groups of tables

- **Group / multi-company**: `p2_entities`, `p2_group_accounts`, `p2_group_journal_entries`,
  `p2_group_journal_lines`, `p2_ic_transactions`, `p2_eliminations`.
- **Multi-currency (IAS 21)**: `p2_currencies`, `p2_fx_rates`, `p2_fx_revaluations`.
- **IFRS engine**: `p2_ifrs15_contracts`, `p2_ifrs15_obligations`, `p2_ifrs16_leases`,
  `p2_ias16_assets`, `p2_ias36_tests`, `p2_ias12_items`, `p2_ias37_provisions`.
- **Modeling**: `p2_assumptions`, `p2_model_runs`.
- **Corporate finance**: `p2_capex_projects`, `p2_financing_facilities_corp`,
  `p2_dividend_policies`.
- **Contracting**: `p2_contracts`, `p2_contract_milestones`, `p2_progress_billings`.
- **Catering / Hajj**: `p2_catering_orders`, `p2_camps`, `p2_pilgrim_packages`,
  `p2_pilgrim_bookings`.
- **Treasury**: `p2_bank_accounts`, `p2_facilities`, `p2_covenants`, `p2_liquidity_snapshots`.
- **Compliance**: `p2_vat_returns`, `p2_zakat_workings`, `p2_wht_register`, `p2_gosi`,
  `p2_saudization`, `p2_zatca_readiness`.
- **Security**: `p2_mfa_secrets`, `p2_sessions`, `p2_login_attempts`, `p2_approvals`,
  `p2_sod_rules`, `p2_backups`.

## Design rules

- Phase 1 tables are never altered; Phase 2 posts to the separate group ledger
  (`p2_group_journal_entries` / `p2_group_journal_lines`).
- Money columns use integer minor units via the `Money` type; raw SQL sums must use
  `type_coerce(col, Money)`.
- All rows are fictional demonstration data.
