"""Phase 2 tables. Separate module so Phase 1 schema and tests stay untouched.

Money columns reuse the integer-minor-unit Money type (2 dp) in each row's own currency.
Rates and percentages are Float (configurable inputs, not ledger amounts).
"""
from datetime import datetime

from sqlalchemy import (Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint)

from ..db import Base, Money

CURRENCIES = ["SAR", "USD", "EUR", "GBP", "EGP"]


# ---- Module 1: multi-company -----------------------------------------------------------
class Entity(Base):
    __tablename__ = "p2_entities"
    id = Column(Integer, primary_key=True)
    code = Column(String(32), unique=True, nullable=False)
    name_en = Column(String(120), nullable=False)
    name_ar = Column(String(120), nullable=False)
    country = Column(String(32), default="SA")
    functional_ccy = Column(String(32), default="SAR")
    ownership_pct = Column(Float, default=100.0)   # parent's ownership
    is_parent = Column(Boolean, default=False)
    hist_rate = Column(Float, default=1.0)          # rate on capital injection date (to SAR)
    active = Column(Boolean, default=True)


class Branch(Base):
    __tablename__ = "p2_branches"
    id = Column(Integer, primary_key=True)
    entity_id = Column(Integer, ForeignKey("p2_entities.id"), nullable=False)
    code = Column(String(32), unique=True, nullable=False)
    name_en = Column(String(120), nullable=False)
    name_ar = Column(String(120), nullable=False)
    city = Column(String(40))


class GJournal(Base):
    """Group-ledger journal (entity ledgers other than the Phase 1 ALFA ledger, plus Phase 2 adjustments)."""
    __tablename__ = "p2_journals"
    id = Column(Integer, primary_key=True)
    entity_id = Column(Integer, ForeignKey("p2_entities.id"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("p2_branches.id"))
    ref = Column(String(30), unique=True, nullable=False)
    date = Column(Date, nullable=False, index=True)
    description = Column(String(250), nullable=False)
    source = Column(String(40), default="MANUAL")
    ic_ref = Column(String(30), index=True)          # shared reference across both sides of an IC transaction
    ic_partner_id = Column(Integer, ForeignKey("p2_entities.id"))
    currency = Column(String(32), default="SAR")      # transaction currency
    rate = Column(Float, default=1.0)                # transaction ccy -> entity functional ccy
    created_by = Column(String(50), default="system")
    lines = None


class GLine(Base):
    __tablename__ = "p2_lines"
    id = Column(Integer, primary_key=True)
    journal_id = Column(Integer, ForeignKey("p2_journals.id"), nullable=False, index=True)
    account = Column(String(32), nullable=False, index=True)
    debit = Column(Money, default=0, nullable=False)    # functional currency
    credit = Column(Money, default=0, nullable=False)
    fc_amount = Column(Money)                            # signed amount in transaction currency (Dr +, Cr -)
    memo = Column(String(200))


class PeriodLock(Base):
    __tablename__ = "p2_period_locks"
    id = Column(Integer, primary_key=True)
    entity_id = Column(Integer, ForeignKey("p2_entities.id"), nullable=False)
    year = Column(Integer, nullable=False)
    month = Column(Integer, nullable=False)
    locked_by = Column(String(50))
    __table_args__ = (UniqueConstraint("entity_id", "year", "month"),)


class UserEntityAccess(Base):
    __tablename__ = "p2_user_entity_access"
    id = Column(Integer, primary_key=True)
    username = Column(String(50), nullable=False, index=True)
    entity_code = Column(String(32), nullable=False)
    level = Column(String(32), default="READ")       # READ | POST | ADMIN
    __table_args__ = (UniqueConstraint("username", "entity_code"),)


# ---- Module 2: FX ---------------------------------------------------------------------------
class FxRate(Base):
    __tablename__ = "p2_fx_rates"
    id = Column(Integer, primary_key=True)
    date = Column(Date, nullable=False)
    ccy = Column(String(32), nullable=False)
    kind = Column(String(32), default="SPOT")          # SPOT | AVERAGE
    rate_to_sar = Column(Float, nullable=False)       # SAR per 1 unit of ccy
    source = Column(String(40), default="configured (fictional sample)")
    __table_args__ = (UniqueConstraint("date", "ccy", "kind"),)


class FxOpenItem(Base):
    """Monetary item in foreign currency awaiting settlement or revaluation (IAS 21.23)."""
    __tablename__ = "p2_fx_open_items"
    id = Column(Integer, primary_key=True)
    entity_id = Column(Integer, ForeignKey("p2_entities.id"), nullable=False)
    kind = Column(String(32), nullable=False)          # AR | AP | LOAN | BANK
    ref = Column(String(30), unique=True, nullable=False)
    ccy = Column(String(32), nullable=False)
    fc_amount = Column(Money, nullable=False)         # outstanding, in ccy
    carrying_rate = Column(Float, nullable=False)     # rate (ccy->functional) at which it is carried now
    date = Column(Date, nullable=False)
    settled = Column(Boolean, default=False)
    control_account = Column(String(32), nullable=False)


# ---- Module 3: IFRS -------------------------------------------------------------------------
class IfrsPolicy(Base):
    __tablename__ = "p2_ifrs_policies"
    id = Column(Integer, primary_key=True)
    standard = Column(String(32), nullable=False)
    key = Column(String(40), nullable=False)
    value = Column(String(60), nullable=False)
    description = Column(String(250))
    __table_args__ = (UniqueConstraint("standard", "key"),)


class Ifrs15Contract(Base):
    __tablename__ = "p2_ifrs15_contracts"
    id = Column(Integer, primary_key=True)
    code = Column(String(40), unique=True, nullable=False)
    customer = Column(String(120), nullable=False)
    start = Column(Date, nullable=False)
    end = Column(Date, nullable=False)
    transaction_price = Column(Money, nullable=False)
    variable_consideration = Column(Money, default=0)
    vc_constraint_pct = Column(Float, default=0.0)    # share of variable consideration excluded (constraint)
    billed_to_date = Column(Money, default=0)


class Ifrs15Obligation(Base):
    __tablename__ = "p2_ifrs15_obligations"
    id = Column(Integer, primary_key=True)
    contract_id = Column(Integer, ForeignKey("p2_ifrs15_contracts.id"), nullable=False)
    name = Column(String(80), nullable=False)
    standalone_price = Column(Money, nullable=False)
    method = Column(String(32), nullable=False)       # OVER_TIME | POINT_IN_TIME
    progress_pct = Column(Float, default=0.0)         # measured progress to the reporting date (input method)
    delivered = Column(Boolean, default=False)


class Lease(Base):
    __tablename__ = "p2_leases"
    id = Column(Integer, primary_key=True)
    code = Column(String(40), unique=True, nullable=False)
    description = Column(String(120), nullable=False)
    start = Column(Date, nullable=False)
    term_months = Column(Integer, nullable=False)
    payment = Column(Money, nullable=False)           # per period
    period_months = Column(Integer, default=1)
    ibr = Column(Float, nullable=False)                # annual incremental borrowing rate
    in_advance = Column(Boolean, default=False)
    low_value = Column(Boolean, default=False)         # exemption IFRS 16.5
    short_term = Column(Boolean, default=False)


class FinInstrument(Base):
    __tablename__ = "p2_fin_instruments"
    id = Column(Integer, primary_key=True)
    code = Column(String(40), unique=True, nullable=False)
    description = Column(String(120), nullable=False)
    classification = Column(String(32), nullable=False)  # AC | FVOCI | FVTPL
    principal = Column(Money, nullable=False)
    transaction_cost = Column(Money, default=0)
    coupon_rate = Column(Float, default=0.0)
    term_years = Column(Integer, nullable=False)
    start = Column(Date, nullable=False)
    fair_value = Column(Money)
    stage = Column(Integer, default=1)
    pd = Column(Float, default=0.01)
    lgd = Column(Float, default=0.45)


class EclMatrix(Base):
    __tablename__ = "p2_ecl_matrix"
    id = Column(Integer, primary_key=True)
    bucket = Column(String(32), unique=True, nullable=False)
    loss_rate = Column(Float, nullable=False)
    forward_adj = Column(Float, default=0.0)          # forward-looking overlay (additive)


class NrvTest(Base):
    __tablename__ = "p2_nrv_tests"
    id = Column(Integer, primary_key=True)
    item_code = Column(String(40), nullable=False)
    description = Column(String(120))
    qty = Column(Float, nullable=False)
    cost_unit = Column(Money, nullable=False)
    selling_price_unit = Column(Money, nullable=False)
    cost_to_sell_unit = Column(Money, default=0)


class ImpairmentTest(Base):
    __tablename__ = "p2_impairment_tests"
    id = Column(Integer, primary_key=True)
    cgu = Column(String(80), nullable=False)
    carrying_amount = Column(Money, nullable=False)
    goodwill = Column(Money, default=0)
    fvlcd = Column(Money, nullable=False)
    cash_flows = Column(String(300), nullable=False)  # comma separated forecast cash flows
    terminal_growth = Column(Float, default=0.02)
    discount_rate = Column(Float, nullable=False)


class Provision(Base):
    __tablename__ = "p2_provisions"
    id = Column(Integer, primary_key=True)
    description = Column(String(160), nullable=False)
    category = Column(String(40), nullable=False)     # PROVISION | CONTINGENT_LIABILITY | CONTINGENT_ASSET
    probability = Column(Float, nullable=False)
    best_estimate = Column(Money, nullable=False)
    years_to_settle = Column(Float, default=1.0)
    discount_rate = Column(Float, default=0.05)
    carried = Column(Money, default=0)


class TempDiff(Base):
    __tablename__ = "p2_temp_diffs"
    id = Column(Integer, primary_key=True)
    description = Column(String(120), nullable=False)
    kind = Column(String(32), nullable=False)          # ASSET | LIABILITY
    carrying = Column(Money, nullable=False)
    tax_base = Column(Money, nullable=False)
    taxable_share = Column(Float, default=0.0)        # share of profits taxable (non-Saudi shareholders)


# ---- Module 4/5: modelling inputs ------------------------------------------------------------
class ModelAssumption(Base):
    __tablename__ = "p2_model_assumptions"
    id = Column(Integer, primary_key=True)
    model = Column(String(30), nullable=False)
    key = Column(String(40), nullable=False)
    value = Column(Float, nullable=False)
    label_en = Column(String(80))
    label_ar = Column(String(80))
    __table_args__ = (UniqueConstraint("model", "key"),)


# ---- Module 6: contracting -------------------------------------------------------------------
class BoqItem(Base):
    __tablename__ = "p2_boq"
    id = Column(Integer, primary_key=True)
    project_code = Column(String(32), nullable=False, index=True)
    item_no = Column(String(32), nullable=False)
    description = Column(String(160), nullable=False)
    unit = Column(String(32), nullable=False)
    qty = Column(Float, nullable=False)
    unit_cost = Column(Money, nullable=False)          # estimated direct cost
    markup_pct = Column(Float, default=15.0)
    executed_qty = Column(Float, default=0.0)
    actual_cost_to_date = Column(Money, default=0)
    __table_args__ = (UniqueConstraint("project_code", "item_no"),)


class Ipc(Base):
    __tablename__ = "p2_ipcs"
    id = Column(Integer, primary_key=True)
    project_code = Column(String(32), nullable=False, index=True)
    no = Column(Integer, nullable=False)
    date = Column(Date, nullable=False)
    cumulative_work_done = Column(Money, nullable=False)
    retention_pct = Column(Float, default=10.0)
    advance_recovery_pct = Column(Float, default=10.0)
    status = Column(String(32), default="CERTIFIED")
    __table_args__ = (UniqueConstraint("project_code", "no"),)


class VariationOrder(Base):
    __tablename__ = "p2_variation_orders"
    id = Column(Integer, primary_key=True)
    project_code = Column(String(32), nullable=False, index=True)
    no = Column(String(32), nullable=False)
    description = Column(String(160))
    value = Column(Money, nullable=False)
    cost = Column(Money, default=0)
    status = Column(String(32), default="APPROVED")   # APPROVED | PENDING | REJECTED


class Claim(Base):
    __tablename__ = "p2_claims"
    id = Column(Integer, primary_key=True)
    project_code = Column(String(32), nullable=False, index=True)
    no = Column(String(32), nullable=False)
    description = Column(String(160))
    amount = Column(Money, nullable=False)
    probability = Column(Float, default=0.5)
    status = Column(String(32), default="SUBMITTED")


class ProjectCostForecast(Base):
    __tablename__ = "p2_project_forecast"
    id = Column(Integer, primary_key=True)
    project_code = Column(String(32), nullable=False, index=True)
    cost_to_date = Column(Money, nullable=False)
    cost_to_complete = Column(Money, nullable=False)
    months_remaining = Column(Integer, default=6)
    payment_delay_days = Column(Integer, default=60)


# ---- Module 7: catering / Hajj ------------------------------------------------------------------
class CateringLine(Base):
    __tablename__ = "p2_catering_costs"
    id = Column(Integer, primary_key=True)
    contract = Column(String(40), nullable=False, index=True)
    season = Column(String(40), nullable=False)
    category = Column(String(32), nullable=False)     # FOOD LABOR OVERHEAD PROCUREMENT TRANSPORT WASTE
    amount = Column(Money, nullable=False)


class CateringContract(Base):
    __tablename__ = "p2_catering_contracts"
    id = Column(Integer, primary_key=True)
    code = Column(String(40), unique=True, nullable=False)
    name_en = Column(String(120), nullable=False)
    name_ar = Column(String(120), nullable=False)
    season = Column(String(40), nullable=False)
    kind = Column(String(32), default="CATERING")     # CATERING | HAJJ
    meals_served = Column(Float, nullable=False)
    meals_wasted = Column(Float, default=0)
    pilgrims = Column(Float, default=0)
    days = Column(Integer, default=1)
    price_per_meal = Column(Money, default=0)
    price_per_pilgrim = Column(Money, default=0)


# ---- Module 8: treasury ---------------------------------------------------------------------------
class BankFacility(Base):
    __tablename__ = "p2_bank_facilities"
    id = Column(Integer, primary_key=True)
    bank = Column(String(60), nullable=False)
    kind = Column(String(40), nullable=False)         # TERM_LOAN | REVOLVER | LG | LC | OVERDRAFT
    limit = Column(Money, nullable=False)
    drawn = Column(Money, default=0)
    rate_pct = Column(Float, default=6.0)
    maturity = Column(Date, nullable=False)
    amortizing = Column(Boolean, default=False)


class Covenant(Base):
    __tablename__ = "p2_covenants"
    id = Column(Integer, primary_key=True)
    bank = Column(String(60), nullable=False)
    metric = Column(String(30), nullable=False)       # NET_DEBT_EBITDA CURRENT_RATIO DSCR GEARING
    op = Column(String(32), nullable=False)            # <= or >=
    threshold = Column(Float, nullable=False)


# ---- Module 9: compliance ----------------------------------------------------------------------------
class WhtRecord(Base):
    __tablename__ = "p2_wht"
    id = Column(Integer, primary_key=True)
    date = Column(Date, nullable=False)
    payee = Column(String(120), nullable=False)
    payment_type = Column(String(30), nullable=False)
    gross = Column(Money, nullable=False)
    rate_pct = Column(Float, nullable=False)
    withheld = Column(Money, nullable=False)


class EInvoice(Base):
    __tablename__ = "p2_einvoices"
    id = Column(Integer, primary_key=True)
    number = Column(String(30), unique=True, nullable=False)
    issue_dt = Column(DateTime, nullable=False)
    seller_name = Column(String(120), nullable=False)
    seller_vat = Column(String(32), nullable=False)
    buyer_name = Column(String(120))
    net = Column(Money, nullable=False)
    vat = Column(Money, nullable=False)
    total = Column(Money, nullable=False)
    xml = Column(Text, nullable=False)
    qr_b64 = Column(Text, nullable=False)
    status = Column(String(40), default="GENERATED_NOT_SUBMITTED")


# ---- Module 11: security -------------------------------------------------------------------------------
class UserMfa(Base):
    __tablename__ = "p2_user_mfa"
    username = Column(String(50), primary_key=True)
    secret = Column(String(64), nullable=False)
    enabled = Column(Boolean, default=False)
    last_counter = Column(Integer, default=0)


class AuthSession(Base):
    __tablename__ = "p2_sessions"
    jti = Column(String(40), primary_key=True)
    username = Column(String(50), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_seen = Column(DateTime, default=datetime.utcnow)
    revoked = Column(Boolean, default=False)
    ip = Column(String(45))


class LoginAttempt(Base):
    __tablename__ = "p2_login_attempts"
    id = Column(Integer, primary_key=True)
    username = Column(String(50), nullable=False, index=True)
    at = Column(DateTime, default=datetime.utcnow)
    success = Column(Boolean, default=False)


class ApprovalRequest(Base):
    __tablename__ = "p2_approvals"
    id = Column(Integer, primary_key=True)
    kind = Column(String(30), nullable=False)         # PAYMENT, FX_RATE, POLICY_CHANGE, PERIOD_UNLOCK ...
    description = Column(String(200))
    amount = Column(Money, default=0)
    requested_by = Column(String(50), nullable=False)
    status = Column(String(32), default="PENDING")    # PENDING APPROVED REJECTED
    approvals = Column(Text, default="")              # comma separated "user:role"
    required_levels = Column(Integer, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)
    payload = Column(Text, default="")


class SchemaMigration(Base):
    __tablename__ = "p2_schema_migrations"
    version = Column(String(40), primary_key=True)
    name = Column(String(80))
    applied_at = Column(DateTime, default=datetime.utcnow)
