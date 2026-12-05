"""Phase 3 (v2.1.0) tables. All names are prefixed p3_ and every row carries tenant_id so p3 data
can be isolated per tenant (see tenancy.py). Created by migration 002 (app/p3/migrate.py)."""
from datetime import datetime

from sqlalchemy import (Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint)

from ..db import Base, Money


class Tenanted:
    tenant_id = Column(String(40), nullable=False, default="default", index=True)


# ---- Module A: audit ---------------------------------------------------------------------------
class AuditEngagement(Tenanted, Base):
    __tablename__ = "p3_audit_engagements"
    id = Column(Integer, primary_key=True)
    code = Column(String(40), unique=True, nullable=False)
    client = Column(String(120), nullable=False)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    status = Column(String(20), default="PLANNING")      # PLANNING FIELDWORK REVIEW COMPLETED
    benchmark = Column(String(20))                       # REVENUE ASSETS PBT EQUITY
    benchmark_value = Column(Money)
    overall_materiality = Column(Money)
    performance_materiality = Column(Money)
    trivial_threshold = Column(Money)
    risk_json = Column(Text)                             # risk assessment rows, JSON
    created_by = Column(String(50))
    created_at = Column(DateTime, default=datetime.utcnow)


class AuditProcedure(Tenanted, Base):
    __tablename__ = "p3_audit_procedures"
    id = Column(Integer, primary_key=True)
    engagement_id = Column(Integer, ForeignKey("p3_audit_engagements.id"), nullable=False, index=True)
    area = Column(String(60), nullable=False)
    assertion = Column(String(40))
    kind = Column(String(20), default="SUBSTANTIVE")     # SUBSTANTIVE CONTROL ANALYTICAL CONFIRMATION INVENTORY ASSET
    description = Column(String(300), nullable=False)
    preparer = Column(String(50), nullable=False)
    reviewer = Column(String(50), nullable=False)
    status = Column(String(20), default="NOT_STARTED")   # NOT_STARTED IN_PROGRESS PREPARED REVIEWED
    conclusion = Column(String(300))
    working_paper_ref = Column(String(40))
    prepared_at = Column(DateTime)
    reviewed_at = Column(DateTime)


class AuditEvidence(Tenanted, Base):
    __tablename__ = "p3_audit_evidence"
    id = Column(Integer, primary_key=True)
    procedure_id = Column(Integer, ForeignKey("p3_audit_procedures.id"), nullable=False, index=True)
    kind = Column(String(30))
    description = Column(String(250))
    sha256 = Column(String(64))
    uri = Column(String(300))
    added_by = Column(String(50))
    added_at = Column(DateTime, default=datetime.utcnow)


class AuditConfirmation(Tenanted, Base):
    __tablename__ = "p3_audit_confirmations"
    id = Column(Integer, primary_key=True)
    engagement_id = Column(Integer, ForeignKey("p3_audit_engagements.id"), nullable=False, index=True)
    kind = Column(String(10), nullable=False)            # BANK AR AP
    counterparty = Column(String(120), nullable=False)
    book_amount = Column(Money, nullable=False)
    confirmed_amount = Column(Money)
    status = Column(String(12), default="SENT")          # SENT RECEIVED EXCEPTION
    sent_on = Column(Date)
    received_on = Column(Date)
    note = Column(String(250))


# ---- Module B: cost engineering ------------------------------------------------------------------
class CostRecord(Tenanted, Base):
    """A cost fact tied to a posted journal entry (the 'actual transaction'). entry_id is mandatory."""
    __tablename__ = "p3_cost_records"
    id = Column(Integer, primary_key=True)
    domain = Column(String(16), nullable=False)          # MFG CONTRACT CATERING
    object_ref = Column(String(40), nullable=False)      # product / project / contract code
    category = Column(String(24), nullable=False)        # MATERIAL LABOR OVERHEAD MACHINE SUBCON EQUIPMENT KITCHEN COLD_STORAGE TRANSPORT DISTRIBUTION WASTE
    period = Column(String(7), nullable=False)           # YYYY-MM
    qty = Column(Float, default=0.0)
    amount = Column(Money, nullable=False)
    entry_id = Column(Integer, ForeignKey("journal_entries.id"), nullable=False, index=True)
    note = Column(String(200))


class StandardCost(Tenanted, Base):
    __tablename__ = "p3_standard_costs"
    id = Column(Integer, primary_key=True)
    product = Column(String(40), nullable=False)
    category = Column(String(24), nullable=False)
    std_qty_per_unit = Column(Float, nullable=False)
    std_price = Column(Money, nullable=False)
    __table_args__ = (UniqueConstraint("tenant_id", "product", "category"),)


class BoqItem(Tenanted, Base):
    __tablename__ = "p3_boq_items"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    code = Column(String(20), nullable=False)
    description = Column(String(200))
    unit = Column(String(10))
    qty = Column(Float, nullable=False)
    rate = Column(Money, nullable=False)
    budget_cost = Column(Money, nullable=False)


class Ipc(Tenanted, Base):
    """Interim payment certificate. cumulative_work_done is the certified gross to date."""
    __tablename__ = "p3_ipcs"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    number = Column(Integer, nullable=False)
    date = Column(Date, nullable=False)
    cumulative_work_done = Column(Money, nullable=False)
    retention_pct = Column(Float, default=0.10)
    advance_recovery = Column(Money, default=0)
    status = Column(String(12), default="CERTIFIED")
    __table_args__ = (UniqueConstraint("tenant_id", "project_id", "number"),)


class VariationOrder(Tenanted, Base):
    __tablename__ = "p3_variation_orders"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    code = Column(String(20), nullable=False)
    kind = Column(String(10), default="VO")              # VO CLAIM
    description = Column(String(200))
    value = Column(Money, nullable=False)
    status = Column(String(12), default="SUBMITTED")     # SUBMITTED APPROVED REJECTED


class Recipe(Tenanted, Base):
    __tablename__ = "p3_recipes"
    id = Column(Integer, primary_key=True)
    code = Column(String(30), nullable=False)
    name = Column(String(100))
    portions = Column(Float, nullable=False)
    yield_loss_pct = Column(Float, default=0.0)
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)


class RecipeItem(Tenanted, Base):
    __tablename__ = "p3_recipe_items"
    id = Column(Integer, primary_key=True)
    recipe_id = Column(Integer, ForeignKey("p3_recipes.id"), nullable=False, index=True)
    ingredient = Column(String(60), nullable=False)
    qty = Column(Float, nullable=False)
    unit_cost = Column(Money, nullable=False)


# ---- Module C: tax configuration (versioned, source-referenced) -------------------------------------
class TaxConfig(Tenanted, Base):
    __tablename__ = "p3_tax_config"
    id = Column(Integer, primary_key=True)
    key = Column(String(60), nullable=False)
    value = Column(String(60), nullable=False)
    effective_from = Column(Date, nullable=False)
    source_note = Column(String(300))                    # where the rate comes from; operator must verify against ZATCA
    verified_by = Column(String(50))                     # empty until a human verifies against the official source
    __table_args__ = (UniqueConstraint("tenant_id", "key", "effective_from"),)


class ZatcaSubmission(Tenanted, Base):
    __tablename__ = "p3_zatca_submissions"
    id = Column(Integer, primary_key=True)
    invoice_number = Column(String(40), nullable=False, index=True)
    mode = Column(String(12), nullable=False)            # CLEARANCE REPORTING
    status = Column(String(16), default="QUEUED")        # QUEUED SUBMITTED ACCEPTED REJECTED FAILED
    attempts = Column(Integer, default=0)
    last_error = Column(String(400))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


class ZatcaConnection(Tenanted, Base):
    """API connection profile. No secrets are stored here: credentials live outside the database."""
    __tablename__ = "p3_zatca_connections"
    id = Column(Integer, primary_key=True)
    environment = Column(String(16), default="SANDBOX")  # SANDBOX SIMULATION PRODUCTION
    base_url = Column(String(200))
    credential_ref = Column(String(100))
    onboarded = Column(Boolean, default=False)
    notes = Column(String(300))


# ---- Module D: bank reconciliation --------------------------------------------------------------
class BankImportBatch(Tenanted, Base):
    __tablename__ = "p3_bank_batches"
    id = Column(Integer, primary_key=True)
    bank_account_id = Column(Integer, ForeignKey("bank_accounts.id"), nullable=False)
    filename = Column(String(200))
    sha256 = Column(String(64), nullable=False)
    lines_new = Column(Integer, default=0)
    lines_duplicate = Column(Integer, default=0)
    status = Column(String(12), default="IMPORTED")      # IMPORTED MATCHED APPROVED
    imported_by = Column(String(50))
    approved_by = Column(String(50))
    __table_args__ = (UniqueConstraint("tenant_id", "bank_account_id", "sha256"),)


class BankMatch(Tenanted, Base):
    __tablename__ = "p3_bank_matches"
    id = Column(Integer, primary_key=True)
    statement_line_id = Column(Integer, ForeignKey("bank_statement_lines.id"), nullable=False, unique=True)
    journal_line_id = Column(Integer, ForeignKey("journal_lines.id"), nullable=False)
    kind = Column(String(16))                            # EXACT REFERENCE FUZZY MANUAL
    score = Column(Float)


class PaymentPlanItem(Tenanted, Base):
    __tablename__ = "p3_payment_plan"
    id = Column(Integer, primary_key=True)
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=False)
    scheduled_date = Column(Date, nullable=False)
    amount = Column(Money, nullable=False)
    priority = Column(Integer, default=3)
    status = Column(String(12), default="PROPOSED")      # PROPOSED APPROVED PAID


# ---- Module E: FP&A -----------------------------------------------------------------------------
class BudgetVersion(Tenanted, Base):
    __tablename__ = "p3_budget_versions"
    id = Column(Integer, primary_key=True)
    name = Column(String(60), nullable=False)
    kind = Column(String(12), nullable=False)            # ANNUAL ROLLING FORECAST
    year = Column(Integer, nullable=False)
    version = Column(Integer, default=1)
    status = Column(String(12), default="DRAFT")         # DRAFT APPROVED SUPERSEDED
    reason = Column(String(250))
    created_by = Column(String(50))
    approved_by = Column(String(50))
    __table_args__ = (UniqueConstraint("tenant_id", "name", "version"),)


class BudgetLine(Tenanted, Base):
    __tablename__ = "p3_budget_lines"
    id = Column(Integer, primary_key=True)
    version_id = Column(Integer, ForeignKey("p3_budget_versions.id"), nullable=False, index=True)
    account_code = Column(String(10), nullable=False)
    department = Column(String(30))
    project_code = Column(String(12))
    month = Column(Integer, nullable=False)
    amount = Column(Money, nullable=False)


class VarianceNote(Tenanted, Base):
    __tablename__ = "p3_variance_notes"
    id = Column(Integer, primary_key=True)
    version_id = Column(Integer, ForeignKey("p3_budget_versions.id"), nullable=False)
    account_code = Column(String(10), nullable=False)
    month = Column(Integer)
    explanation = Column(String(400), nullable=False)
    author = Column(String(50))


# ---- Module G: versioned accounting policy, revaluation ------------------------------------------
class PolicyVersion(Tenanted, Base):
    __tablename__ = "p3_policy_versions"
    id = Column(Integer, primary_key=True)
    standard = Column(String(20), nullable=False)
    key = Column(String(40), nullable=False)
    value = Column(String(80), nullable=False)
    version = Column(Integer, nullable=False)
    effective_from = Column(Date, nullable=False)
    proposed_by = Column(String(50), nullable=False)
    approved_by = Column(String(50))                     # professional review: must differ from proposer
    rationale = Column(String(300))
    __table_args__ = (UniqueConstraint("tenant_id", "standard", "key", "version"),)


class Revaluation(Tenanted, Base):
    __tablename__ = "p3_revaluations"
    id = Column(Integer, primary_key=True)
    asset_id = Column(Integer, ForeignKey("fixed_assets.id"), nullable=False, index=True)
    date = Column(Date, nullable=False)
    carrying_before = Column(Money, nullable=False)
    fair_value = Column(Money, nullable=False)
    surplus_to_oci = Column(Money, default=0)
    loss_to_pl = Column(Money, default=0)
    reversal_to_pl = Column(Money, default=0)
    entry_id = Column(Integer, ForeignKey("journal_entries.id"))


class EclConfig(Tenanted, Base):
    __tablename__ = "p3_ecl_config"
    id = Column(Integer, primary_key=True)
    name = Column(String(40), nullable=False)
    methodology = Column(String(20), nullable=False)     # MATRIX PD_LGD_EAD
    json_params = Column(Text, nullable=False)
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)


# ---- Module J: security ----------------------------------------------------------------------------
class MakerChecker(Tenanted, Base):
    __tablename__ = "p3_maker_checker"
    id = Column(Integer, primary_key=True)
    kind = Column(String(30), nullable=False)
    description = Column(String(250))
    amount = Column(Money, default=0)
    payload = Column(Text)
    maker = Column(String(50), nullable=False)
    status = Column(String(12), default="PENDING")       # PENDING APPROVED REJECTED
    required_levels = Column(Integer, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)


class MakerCheckerStep(Tenanted, Base):
    __tablename__ = "p3_maker_checker_steps"
    id = Column(Integer, primary_key=True)
    request_id = Column(Integer, ForeignKey("p3_maker_checker.id"), nullable=False, index=True)
    level = Column(Integer, nullable=False)
    checker = Column(String(50), nullable=False)
    role = Column(String(30), nullable=False)
    decision = Column(String(10), nullable=False)        # APPROVE REJECT
    decided_at = Column(DateTime, default=datetime.utcnow)
    __table_args__ = (UniqueConstraint("request_id", "level"),)


class SecurityEvent(Base):
    """Append-only, hash-chained security/audit events with a per-row HMAC. Updates and deletes are
    blocked by the ORM guard and, on PostgreSQL and SQLite, by database triggers (see security3.py)."""
    __tablename__ = "p3_security_events"
    id = Column(Integer, primary_key=True)
    ts = Column(DateTime, default=datetime.utcnow, index=True)
    tenant_id = Column(String(40), default="default", index=True)
    actor = Column(String(50))
    event = Column(String(40), nullable=False)
    entity = Column(String(40))
    entity_id = Column(String(40))
    detail = Column(Text)
    prev_hash = Column(String(64), nullable=False)
    hash = Column(String(64), nullable=False)
    hmac = Column(String(64), nullable=False)


# ---- Module L: data warehouse (star schema) --------------------------------------------------------
class DimDate(Base):
    __tablename__ = "dw_dim_date"
    date_key = Column(Integer, primary_key=True)         # YYYYMMDD
    date = Column(Date, nullable=False)
    year = Column(Integer)
    quarter = Column(Integer)
    month = Column(Integer)
    month_name = Column(String(12))


class DimAccount(Base):
    __tablename__ = "dw_dim_account"
    account_key = Column(Integer, primary_key=True)
    code = Column(String(10), nullable=False)
    name_en = Column(String(120))
    name_ar = Column(String(120))
    type = Column(String(20))
    subtype = Column(String(30))


class DimEntity(Base):
    __tablename__ = "dw_dim_entity"
    entity_key = Column(Integer, primary_key=True)
    code = Column(String(32), nullable=False)
    name = Column(String(120))
    currency = Column(String(8))


class DimParty(Base):
    __tablename__ = "dw_dim_party"
    party_key = Column(Integer, primary_key=True)
    kind = Column(String(10))                            # CUSTOMER SUPPLIER
    code = Column(String(20))
    name = Column(String(120))


class FactGL(Base):
    __tablename__ = "dw_fact_gl"
    id = Column(Integer, primary_key=True)
    date_key = Column(Integer, ForeignKey("dw_dim_date.date_key"), index=True)
    account_key = Column(Integer, ForeignKey("dw_dim_account.account_key"), index=True)
    entity_key = Column(Integer, ForeignKey("dw_dim_entity.entity_key"), index=True)
    party_key = Column(Integer, ForeignKey("dw_dim_party.party_key"))
    entry_ref = Column(String(30), index=True)
    debit = Column(Money, nullable=False)
    credit = Column(Money, nullable=False)


class FactKpi(Base):
    __tablename__ = "dw_fact_kpi"
    id = Column(Integer, primary_key=True)
    year = Column(Integer, index=True)
    kpi = Column(String(40), index=True)
    value = Column(Float)
    scope = Column(String(32))                           # entity code or CONSOLIDATED


class EtlRun(Base):
    __tablename__ = "dw_etl_runs"
    id = Column(Integer, primary_key=True)
    started_at = Column(DateTime, default=datetime.utcnow)
    finished_at = Column(DateTime)
    status = Column(String(12))
    rows_loaded = Column(Integer, default=0)
    checks_json = Column(Text)
