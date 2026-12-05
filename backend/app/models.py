"""SQLAlchemy models for ALFA Financial Intelligence & ERP."""
from datetime import datetime, date

from sqlalchemy import (Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint, Index)
from sqlalchemy.orm import relationship

from .db import Base, Money

ACCOUNT_TYPES = ["ASSET", "LIABILITY", "EQUITY", "REVENUE", "COST_OF_REVENUE", "OPEX", "OTHER_INCOME",
                 "FINANCE_COST", "ZAKAT_TAX"]
PL_TYPES = ["REVENUE", "COST_OF_REVENUE", "OPEX", "OTHER_INCOME", "FINANCE_COST", "ZAKAT_TAX"]
ROLES = ["SYSTEM_ADMIN", "FINANCE_MANAGER", "CHIEF_ACCOUNTANT", "ACCOUNTANT", "COST_CONTROLLER",
         "INTERNAL_AUDITOR", "EXECUTIVE"]


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(50), unique=True, nullable=False)
    full_name = Column(String(120), nullable=False)
    full_name_ar = Column(String(120))
    role = Column(String(30), nullable=False)
    password_hash = Column(String(200), nullable=False)
    active = Column(Boolean, default=True)


class Account(Base):
    __tablename__ = "accounts"
    id = Column(Integer, primary_key=True)
    code = Column(String(10), unique=True, nullable=False, index=True)
    name_en = Column(String(120), nullable=False)
    name_ar = Column(String(120), nullable=False)
    type = Column(String(20), nullable=False)
    subtype = Column(String(30), nullable=False)
    normal_side = Column(String(1), nullable=False)  # D or C
    is_control = Column(String(10))  # AR / AP / None
    active = Column(Boolean, default=True)


class CostCenter(Base):
    __tablename__ = "cost_centers"
    id = Column(Integer, primary_key=True)
    code = Column(String(10), unique=True, nullable=False)
    name_en = Column(String(80), nullable=False)
    name_ar = Column(String(80), nullable=False)


class Customer(Base):
    __tablename__ = "customers"
    id = Column(Integer, primary_key=True)
    code = Column(String(10), unique=True, nullable=False)
    name_en = Column(String(120), nullable=False)
    name_ar = Column(String(120), nullable=False)
    vat_no = Column(String(20))
    city = Column(String(40))
    credit_limit = Column(Money, default=0)
    terms_days = Column(Integer, default=30)


class Supplier(Base):
    __tablename__ = "suppliers"
    id = Column(Integer, primary_key=True)
    code = Column(String(10), unique=True, nullable=False)
    name_en = Column(String(120), nullable=False)
    name_ar = Column(String(120), nullable=False)
    vat_no = Column(String(20))
    city = Column(String(40))
    terms_days = Column(Integer, default=30)
    category = Column(String(30))


class Project(Base):
    __tablename__ = "projects"
    id = Column(Integer, primary_key=True)
    code = Column(String(12), unique=True, nullable=False)
    name_en = Column(String(150), nullable=False)
    name_ar = Column(String(150), nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"))
    activity = Column(String(30))
    revenue_account = Column(String(10))
    cost_center_code = Column(String(10))
    contract_value = Column(Money, default=0)
    budget_cost = Column(Money, default=0)  # lifetime budget
    prior_cost = Column(Money, default=0)  # costs before FY2025 (input)
    prior_invoiced = Column(Money, default=0)
    cost_to_complete = Column(Money, default=0)  # PM estimate (input)
    retention_pct = Column(Float, default=0)
    units = Column(Float, default=0)  # e.g. meals served in FY
    unit_name = Column(String(20))
    start_date = Column(Date)
    end_date = Column(Date)
    status = Column(String(20), default="ACTIVE")
    customer = relationship("Customer")


class Period(Base):
    __tablename__ = "periods"
    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)
    month = Column(Integer, nullable=False)
    locked = Column(Boolean, default=False)
    locked_by = Column(String(50))
    __table_args__ = (UniqueConstraint("year", "month"),)


class Sequence(Base):
    __tablename__ = "sequences"
    key = Column(String(40), primary_key=True)
    value = Column(Integer, default=0)


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    id = Column(Integer, primary_key=True)
    ref = Column(String(30), unique=True, nullable=False, index=True)
    date = Column(Date, nullable=False, index=True)
    description = Column(String(250), nullable=False)
    entry_type = Column(String(12), default="GENERAL")  # GENERAL OPENING ADJUSTING CLOSING REVERSAL SYSTEM
    source = Column(String(20), default="MANUAL")
    source_ref = Column(String(30))
    status = Column(String(10), default="DRAFT", index=True)  # DRAFT SUBMITTED APPROVED POSTED REJECTED
    created_by = Column(String(50))
    approved_by = Column(String(50))
    posted_by = Column(String(50))
    created_at = Column(DateTime, default=datetime.utcnow)
    posted_at = Column(DateTime)
    reversal_of_id = Column(Integer, ForeignKey("journal_entries.id"))
    reversed_by_id = Column(Integer)
    total = Column(Money, default=0)
    lines = relationship("JournalLine", back_populates="entry", order_by="JournalLine.line_no",
                         cascade="all, delete-orphan")


class JournalLine(Base):
    __tablename__ = "journal_lines"
    id = Column(Integer, primary_key=True)
    entry_id = Column(Integer, ForeignKey("journal_entries.id"), nullable=False, index=True)
    line_no = Column(Integer, nullable=False)
    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False, index=True)
    debit = Column(Money, default=0, nullable=False)
    credit = Column(Money, default=0, nullable=False)
    description = Column(String(250))
    cost_center_id = Column(Integer, ForeignKey("cost_centers.id"))
    project_id = Column(Integer, ForeignKey("projects.id"), index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), index=True)
    bank_account_id = Column(Integer, ForeignKey("bank_accounts.id"))
    entry = relationship("JournalEntry", back_populates="lines")
    account = relationship("Account")


class Document(Base):
    """AR/AP subledger documents: invoices, credit notes, debit notes."""
    __tablename__ = "documents"
    id = Column(Integer, primary_key=True)
    number = Column(String(30), unique=True, nullable=False)
    kind = Column(String(8), nullable=False, index=True)  # AR_INV AR_CN AP_INV AP_DN
    date = Column(Date, nullable=False)
    due_date = Column(Date)
    customer_id = Column(Integer, ForeignKey("customers.id"), index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), index=True)
    project_id = Column(Integer, ForeignKey("projects.id"))
    cost_center_id = Column(Integer, ForeignKey("cost_centers.id"))
    category = Column(String(30))  # account code of revenue/expense/asset line
    net = Column(Money, nullable=False)
    vat = Column(Money, nullable=False, default=0)
    gross = Column(Money, nullable=False)
    description = Column(String(250))
    is_opening = Column(Boolean, default=False)
    entry_id = Column(Integer, ForeignKey("journal_entries.id"))
    status = Column(String(10), default="POSTED")
    customer = relationship("Customer")
    supplier = relationship("Supplier")
    project = relationship("Project")


class Payment(Base):
    __tablename__ = "payments"
    id = Column(Integer, primary_key=True)
    number = Column(String(30), unique=True, nullable=False)
    kind = Column(String(10), nullable=False)  # AR_RECEIPT AP_PAYMENT
    date = Column(Date, nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"))
    supplier_id = Column(Integer, ForeignKey("suppliers.id"))
    bank_account_id = Column(Integer, ForeignKey("bank_accounts.id"))
    amount = Column(Money, nullable=False)
    method = Column(String(20), default="TRANSFER")
    entry_id = Column(Integer, ForeignKey("journal_entries.id"))


class Allocation(Base):
    __tablename__ = "allocations"
    id = Column(Integer, primary_key=True)
    invoice_id = Column(Integer, ForeignKey("documents.id"), nullable=False, index=True)
    payment_id = Column(Integer, ForeignKey("payments.id"))
    credit_doc_id = Column(Integer, ForeignKey("documents.id"))
    amount = Column(Money, nullable=False)
    date = Column(Date, nullable=False)


class BankAccount(Base):
    __tablename__ = "bank_accounts"
    id = Column(Integer, primary_key=True)
    code = Column(String(10), unique=True)
    name = Column(String(80), nullable=False)
    bank = Column(String(60))
    iban = Column(String(34))
    gl_code = Column(String(10), nullable=False)
    kind = Column(String(10), default="BANK")  # BANK CASH


class BankStatementLine(Base):
    __tablename__ = "bank_statement_lines"
    id = Column(Integer, primary_key=True)
    bank_account_id = Column(Integer, ForeignKey("bank_accounts.id"), nullable=False, index=True)
    date = Column(Date, nullable=False)
    description = Column(String(200))
    amount = Column(Money, nullable=False)  # + deposit, - withdrawal
    reference = Column(String(40))
    journal_line_id = Column(Integer, ForeignKey("journal_lines.id"))
    matched = Column(Boolean, default=False)


class Loan(Base):
    __tablename__ = "loans"
    id = Column(Integer, primary_key=True)
    name = Column(String(80))
    lender = Column(String(60))
    gl_code = Column(String(10))
    original_principal = Column(Money)
    opening_balance = Column(Money)
    rate = Column(Float)
    installment = Column(Money)
    frequency_months = Column(Integer, default=1)
    first_installment = Column(Date)
    facility_limit = Column(Money, default=0)


class Facility(Base):
    __tablename__ = "facilities"
    id = Column(Integer, primary_key=True)
    name = Column(String(80))
    lender = Column(String(60))
    limit = Column(Money)
    drawn = Column(Money)
    rate = Column(Float)
    expiry = Column(Date)
    kind = Column(String(30))


class AssetCategory(Base):
    __tablename__ = "asset_categories"
    id = Column(Integer, primary_key=True)
    code = Column(String(10), unique=True)
    name_en = Column(String(80))
    name_ar = Column(String(80))
    cost_account = Column(String(10))
    accum_account = Column(String(10))
    default_life_months = Column(Integer)
    default_method = Column(String(4), default="SL")


class FixedAsset(Base):
    __tablename__ = "fixed_assets"
    id = Column(Integer, primary_key=True)
    code = Column(String(14), unique=True)
    name = Column(String(120))
    category_id = Column(Integer, ForeignKey("asset_categories.id"))
    cost_center_id = Column(Integer, ForeignKey("cost_centers.id"))
    acquisition_date = Column(Date)
    cost = Column(Money)
    salvage = Column(Money, default=0)
    life_months = Column(Integer)
    method = Column(String(4), default="SL")  # SL straight-line, DB declining balance
    db_rate = Column(Float, default=0)  # annual rate for DB
    opening_accum = Column(Money, default=0)
    status = Column(String(10), default="ACTIVE")
    disposal_date = Column(Date)
    disposal_proceeds = Column(Money)
    category = relationship("AssetCategory")


class DepreciationLine(Base):
    __tablename__ = "depreciation_lines"
    id = Column(Integer, primary_key=True)
    asset_id = Column(Integer, ForeignKey("fixed_assets.id"), index=True)
    year = Column(Integer)
    month = Column(Integer)
    amount = Column(Money)
    entry_id = Column(Integer, ForeignKey("journal_entries.id"))
    __table_args__ = (UniqueConstraint("asset_id", "year", "month"),)


class InventoryItem(Base):
    __tablename__ = "inventory_items"
    id = Column(Integer, primary_key=True)
    sku = Column(String(20), unique=True)
    name_en = Column(String(100))
    name_ar = Column(String(100))
    unit = Column(String(10))
    gl_code = Column(String(10))


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"
    id = Column(Integer, primary_key=True)
    item_id = Column(Integer, ForeignKey("inventory_items.id"), index=True)
    date = Column(Date)
    kind = Column(String(8))  # OPENING RECEIPT ISSUE
    qty = Column(Float)
    value = Column(Money)  # signed: + in, - out
    project_id = Column(Integer, ForeignKey("projects.id"))
    entry_id = Column(Integer, ForeignKey("journal_entries.id"))
    reference = Column(String(30))


class Budget(Base):
    __tablename__ = "budgets"
    id = Column(Integer, primary_key=True)
    year = Column(Integer, index=True)
    month = Column(Integer)
    account_code = Column(String(10), index=True)
    cost_center_code = Column(String(10))
    amount = Column(Money)
    version = Column(String(20), default="APPROVED")


class ScenarioAssumption(Base):
    __tablename__ = "scenarios"
    id = Column(Integer, primary_key=True)
    key = Column(String(20), unique=True)
    name_en = Column(String(40))
    name_ar = Column(String(40))
    revenue_growth = Column(Float)
    direct_cost_ratio = Column(Float)
    opex_growth = Column(Float)
    depreciation = Column(Money)
    finance_costs = Column(Money)
    zakat_rate_on_profit = Column(Float)


class PriorYearFigure(Base):
    __tablename__ = "prior_year_figures"
    id = Column(Integer, primary_key=True)
    year = Column(Integer)
    key = Column(String(30))
    value = Column(Money)
    source = Column(String(120), default="sample_data/fy2024_comparatives.csv (demonstration input)")
    __table_args__ = (UniqueConstraint("year", "key"),)


class RecurringEntry(Base):
    __tablename__ = "recurring_entries"
    id = Column(Integer, primary_key=True)
    name = Column(String(80))
    description = Column(String(200))
    day = Column(Integer, default=28)
    start_date = Column(Date)
    end_date = Column(Date)
    lines_json = Column(Text)  # [{"account":"6106","debit":10000,...}]
    active = Column(Boolean, default=True)
    last_run = Column(Date)


class Attachment(Base):
    __tablename__ = "attachments"
    id = Column(Integer, primary_key=True)
    entity_type = Column(String(20))
    entity_id = Column(Integer)
    filename = Column(String(200))
    content_type = Column(String(80))
    path = Column(String(300))
    uploaded_by = Column(String(50))
    uploaded_at = Column(DateTime, default=datetime.utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True)
    ts = Column(DateTime, default=datetime.utcnow, index=True)
    username = Column(String(50))
    action = Column(String(40))
    entity = Column(String(30))
    entity_id = Column(String(40))
    detail = Column(Text)
    prev_hash = Column(String(64))
    hash = Column(String(64))
