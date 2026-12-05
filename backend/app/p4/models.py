"""v2.2.0 tables (p4_*). Created by migration 003 (app/p4/migrate.py). Every row carries tenant_id."""
from datetime import datetime

from sqlalchemy import Column, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint

from ..db import Base, Money
from ..p3.models import Tenanted


class AuditFinding(Tenanted, Base):
    __tablename__ = "p4_audit_findings"
    id = Column(Integer, primary_key=True)
    engagement_id = Column(Integer, ForeignKey("p3_audit_engagements.id"), nullable=False, index=True)
    procedure_id = Column(Integer, ForeignKey("p3_audit_procedures.id"))
    title = Column(String(200), nullable=False)
    classification = Column(String(24), nullable=False)   # MISSTATEMENT CONTROL_DEFICIENCY COMPLIANCE DISCLOSURE
    severity = Column(String(8), nullable=False)          # LOW MEDIUM HIGH
    amount = Column(Money, default=0)
    status = Column(String(12), default="OPEN")           # OPEN RESPONDED CLOSED
    management_response = Column(String(400))
    raised_by = Column(String(50))
    created_at = Column(DateTime, default=datetime.utcnow)


class AuditReviewNote(Tenanted, Base):
    __tablename__ = "p4_audit_review_notes"
    id = Column(Integer, primary_key=True)
    procedure_id = Column(Integer, ForeignKey("p3_audit_procedures.id"), nullable=False, index=True)
    author = Column(String(50), nullable=False)
    note = Column(String(400), nullable=False)
    status = Column(String(8), default="OPEN")            # OPEN CLEARED
    created_at = Column(DateTime, default=datetime.utcnow)


class AuditWpLink(Tenanted, Base):
    """Links a working paper (procedure) to general ledger accounts."""
    __tablename__ = "p4_audit_wp_links"
    id = Column(Integer, primary_key=True)
    procedure_id = Column(Integer, ForeignKey("p3_audit_procedures.id"), nullable=False, index=True)
    account_code = Column(String(10), nullable=False)
    __table_args__ = (UniqueConstraint("procedure_id", "account_code"),)


class AuditAdjustment(Tenanted, Base):
    __tablename__ = "p4_audit_adjustments"
    id = Column(Integer, primary_key=True)
    engagement_id = Column(Integer, ForeignKey("p3_audit_engagements.id"), nullable=False, index=True)
    account_code = Column(String(10), nullable=False)
    amount = Column(Money, nullable=False)                # + increases the balance, - decreases it
    description = Column(String(300))
    status = Column(String(10), default="PROPOSED")       # PROPOSED ACCEPTED WAIVED
    proposed_by = Column(String(50))


class AuditSample(Tenanted, Base):
    __tablename__ = "p4_audit_samples"
    id = Column(Integer, primary_key=True)
    procedure_id = Column(Integer, ForeignKey("p3_audit_procedures.id"), nullable=False, index=True)
    method = Column(String(12), nullable=False)           # MUS ATTRIBUTE
    population = Column(Integer)
    population_value = Column(Money)
    sample_size = Column(Integer)
    seed = Column(Integer)
    items_json = Column(Text)


class Employee(Tenanted, Base):
    __tablename__ = "p4_employees"
    id = Column(Integer, primary_key=True)
    code = Column(String(20), nullable=False)
    name_en = Column(String(100), nullable=False)
    name_ar = Column(String(100))
    department = Column(String(40))
    basic = Column(Money, nullable=False)
    housing = Column(Money, default=0)
    other_allow = Column(Money, default=0)
    active = Column(Integer, default=1)
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)


class PayrollRun(Tenanted, Base):
    __tablename__ = "p4_payroll_runs"
    id = Column(Integer, primary_key=True)
    period = Column(String(7), nullable=False)
    gross = Column(Money, nullable=False)
    headcount = Column(Integer)
    entry_id = Column(Integer, ForeignKey("journal_entries.id"))
    status = Column(String(12), default="POSTED")
    __table_args__ = (UniqueConstraint("tenant_id", "period"),)


class Bom(Tenanted, Base):
    __tablename__ = "p4_boms"
    id = Column(Integer, primary_key=True)
    product = Column(String(40), nullable=False)
    description = Column(String(120))
    output_qty = Column(Float, default=1.0)
    __table_args__ = (UniqueConstraint("tenant_id", "product"),)


class BomLine(Tenanted, Base):
    __tablename__ = "p4_bom_lines"
    id = Column(Integer, primary_key=True)
    bom_id = Column(Integer, ForeignKey("p4_boms.id"), nullable=False, index=True)
    component = Column(String(60), nullable=False)
    qty = Column(Float, nullable=False)
    std_unit_cost = Column(Money, nullable=False)


class ProductionOrder(Tenanted, Base):
    __tablename__ = "p4_production_orders"
    id = Column(Integer, primary_key=True)
    number = Column(String(20), nullable=False)
    bom_id = Column(Integer, ForeignKey("p4_boms.id"), nullable=False)
    planned_qty = Column(Float, nullable=False)
    good_qty = Column(Float, default=0)
    status = Column(String(12), default="OPEN")           # OPEN COMPLETED
    material_actual = Column(Money, default=0)
    labor_hours = Column(Float, default=0)
    labor_rate = Column(Money, default=0)
    machine_hours = Column(Float, default=0)
    machine_rate = Column(Money, default=0)
    overhead_applied = Column(Money, default=0)
    total_cost = Column(Money, default=0)
    standard_cost = Column(Money, default=0)
    entry_id = Column(Integer, ForeignKey("journal_entries.id"))
    created_by = Column(String(50))
    __table_args__ = (UniqueConstraint("tenant_id", "number"),)


class ValuationRun(Tenanted, Base):
    __tablename__ = "p4_valuation_runs"
    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False)
    method = Column(String(16), nullable=False)           # DCF COMPARABLES
    inputs_json = Column(Text, nullable=False)
    result_json = Column(Text, nullable=False)
    created_by = Column(String(50))
    created_at = Column(DateTime, default=datetime.utcnow)


class ZakatSchedule(Tenanted, Base):
    __tablename__ = "p4_zakat_schedules"
    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)
    inputs_json = Column(Text, nullable=False)
    result_json = Column(Text, nullable=False)
    status = Column(String(10), default="DRAFT")          # DRAFT REVIEWED
    prepared_by = Column(String(50))
    reviewed_by = Column(String(50))
    document_ref = Column(String(120))


class PostingKey(Base):
    """Idempotency key for the unified posting service: one live entry per (source, source_ref, tenant)."""
    __tablename__ = "p4_posting_keys"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(String(40), nullable=False, default="default")
    source = Column(String(30), nullable=False)
    source_ref = Column(String(60), nullable=False)
    entry_id = Column(Integer, ForeignKey("journal_entries.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    __table_args__ = (UniqueConstraint("tenant_id", "source", "source_ref"),)
