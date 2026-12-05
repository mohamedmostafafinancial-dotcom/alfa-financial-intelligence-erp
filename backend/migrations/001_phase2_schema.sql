-- Phase 2 schema (35 tables) - reference SQL (SQLite dialect).
-- Applied automatically by app.p2.migrate at startup; recorded in p2_schema_migrations.


CREATE TABLE p2_approvals (
	id INTEGER NOT NULL, 
	kind VARCHAR(30) NOT NULL, 
	description VARCHAR(200), 
	amount BIGINT, 
	requested_by VARCHAR(50) NOT NULL, 
	status VARCHAR(10), 
	approvals TEXT, 
	required_levels INTEGER, 
	created_at DATETIME, 
	payload TEXT, 
	PRIMARY KEY (id)
);


CREATE TABLE p2_bank_facilities (
	id INTEGER NOT NULL, 
	bank VARCHAR(60) NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	"limit" BIGINT NOT NULL, 
	drawn BIGINT, 
	rate_pct FLOAT, 
	maturity DATE NOT NULL, 
	amortizing BOOLEAN, 
	PRIMARY KEY (id)
);


CREATE TABLE p2_boq (
	id INTEGER NOT NULL, 
	project_code VARCHAR(12) NOT NULL, 
	item_no VARCHAR(12) NOT NULL, 
	description VARCHAR(160) NOT NULL, 
	unit VARCHAR(8) NOT NULL, 
	qty FLOAT NOT NULL, 
	unit_cost BIGINT NOT NULL, 
	markup_pct FLOAT, 
	executed_qty FLOAT, 
	actual_cost_to_date BIGINT, 
	PRIMARY KEY (id), 
	UNIQUE (project_code, item_no)
);


CREATE TABLE p2_catering_contracts (
	id INTEGER NOT NULL, 
	code VARCHAR(20) NOT NULL, 
	name_en VARCHAR(120) NOT NULL, 
	name_ar VARCHAR(120) NOT NULL, 
	season VARCHAR(20) NOT NULL, 
	kind VARCHAR(10), 
	meals_served FLOAT NOT NULL, 
	meals_wasted FLOAT, 
	pilgrims FLOAT, 
	days INTEGER, 
	price_per_meal BIGINT, 
	price_per_pilgrim BIGINT, 
	PRIMARY KEY (id), 
	UNIQUE (code)
);


CREATE TABLE p2_catering_costs (
	id INTEGER NOT NULL, 
	contract VARCHAR(20) NOT NULL, 
	season VARCHAR(20) NOT NULL, 
	category VARCHAR(16) NOT NULL, 
	amount BIGINT NOT NULL, 
	PRIMARY KEY (id)
);


CREATE TABLE p2_claims (
	id INTEGER NOT NULL, 
	project_code VARCHAR(12) NOT NULL, 
	no VARCHAR(12) NOT NULL, 
	description VARCHAR(160), 
	amount BIGINT NOT NULL, 
	probability FLOAT, 
	status VARCHAR(12), 
	PRIMARY KEY (id)
);


CREATE TABLE p2_covenants (
	id INTEGER NOT NULL, 
	bank VARCHAR(60) NOT NULL, 
	metric VARCHAR(30) NOT NULL, 
	op VARCHAR(2) NOT NULL, 
	threshold FLOAT NOT NULL, 
	PRIMARY KEY (id)
);


CREATE TABLE p2_ecl_matrix (
	id INTEGER NOT NULL, 
	bucket VARCHAR(12) NOT NULL, 
	loss_rate FLOAT NOT NULL, 
	forward_adj FLOAT, 
	PRIMARY KEY (id), 
	UNIQUE (bucket)
);


CREATE TABLE p2_einvoices (
	id INTEGER NOT NULL, 
	number VARCHAR(30) NOT NULL, 
	issue_dt DATETIME NOT NULL, 
	seller_name VARCHAR(120) NOT NULL, 
	seller_vat VARCHAR(15) NOT NULL, 
	buyer_name VARCHAR(120), 
	net BIGINT NOT NULL, 
	vat BIGINT NOT NULL, 
	total BIGINT NOT NULL, 
	xml TEXT NOT NULL, 
	qr_b64 TEXT NOT NULL, 
	status VARCHAR(20), 
	PRIMARY KEY (id), 
	UNIQUE (number)
);


CREATE TABLE p2_entities (
	id INTEGER NOT NULL, 
	code VARCHAR(12) NOT NULL, 
	name_en VARCHAR(120) NOT NULL, 
	name_ar VARCHAR(120) NOT NULL, 
	country VARCHAR(3), 
	functional_ccy VARCHAR(3), 
	ownership_pct FLOAT, 
	is_parent BOOLEAN, 
	hist_rate FLOAT, 
	active BOOLEAN, 
	PRIMARY KEY (id), 
	UNIQUE (code)
);


CREATE TABLE p2_fin_instruments (
	id INTEGER NOT NULL, 
	code VARCHAR(20) NOT NULL, 
	description VARCHAR(120) NOT NULL, 
	classification VARCHAR(8) NOT NULL, 
	principal BIGINT NOT NULL, 
	transaction_cost BIGINT, 
	coupon_rate FLOAT, 
	term_years INTEGER NOT NULL, 
	start DATE NOT NULL, 
	fair_value BIGINT, 
	stage INTEGER, 
	pd FLOAT, 
	lgd FLOAT, 
	PRIMARY KEY (id), 
	UNIQUE (code)
);


CREATE TABLE p2_fx_rates (
	id INTEGER NOT NULL, 
	date DATE NOT NULL, 
	ccy VARCHAR(3) NOT NULL, 
	kind VARCHAR(8), 
	rate_to_sar FLOAT NOT NULL, 
	source VARCHAR(40), 
	PRIMARY KEY (id), 
	UNIQUE (date, ccy, kind)
);


CREATE TABLE p2_ifrs15_contracts (
	id INTEGER NOT NULL, 
	code VARCHAR(20) NOT NULL, 
	customer VARCHAR(120) NOT NULL, 
	start DATE NOT NULL, 
	"end" DATE NOT NULL, 
	transaction_price BIGINT NOT NULL, 
	variable_consideration BIGINT, 
	vc_constraint_pct FLOAT, 
	billed_to_date BIGINT, 
	PRIMARY KEY (id), 
	UNIQUE (code)
);


CREATE TABLE p2_ifrs_policies (
	id INTEGER NOT NULL, 
	standard VARCHAR(12) NOT NULL, 
	"key" VARCHAR(40) NOT NULL, 
	value VARCHAR(60) NOT NULL, 
	description VARCHAR(250), 
	PRIMARY KEY (id), 
	UNIQUE (standard, "key")
);


CREATE TABLE p2_impairment_tests (
	id INTEGER NOT NULL, 
	cgu VARCHAR(80) NOT NULL, 
	carrying_amount BIGINT NOT NULL, 
	goodwill BIGINT, 
	fvlcd BIGINT NOT NULL, 
	cash_flows VARCHAR(300) NOT NULL, 
	terminal_growth FLOAT, 
	discount_rate FLOAT NOT NULL, 
	PRIMARY KEY (id)
);


CREATE TABLE p2_ipcs (
	id INTEGER NOT NULL, 
	project_code VARCHAR(12) NOT NULL, 
	no INTEGER NOT NULL, 
	date DATE NOT NULL, 
	cumulative_work_done BIGINT NOT NULL, 
	retention_pct FLOAT, 
	advance_recovery_pct FLOAT, 
	status VARCHAR(10), 
	PRIMARY KEY (id), 
	UNIQUE (project_code, no)
);


CREATE TABLE p2_leases (
	id INTEGER NOT NULL, 
	code VARCHAR(20) NOT NULL, 
	description VARCHAR(120) NOT NULL, 
	start DATE NOT NULL, 
	term_months INTEGER NOT NULL, 
	payment BIGINT NOT NULL, 
	period_months INTEGER, 
	ibr FLOAT NOT NULL, 
	in_advance BOOLEAN, 
	low_value BOOLEAN, 
	short_term BOOLEAN, 
	PRIMARY KEY (id), 
	UNIQUE (code)
);


CREATE TABLE p2_login_attempts (
	id INTEGER NOT NULL, 
	username VARCHAR(50) NOT NULL, 
	at DATETIME, 
	success BOOLEAN, 
	PRIMARY KEY (id)
);


CREATE TABLE p2_model_assumptions (
	id INTEGER NOT NULL, 
	model VARCHAR(30) NOT NULL, 
	"key" VARCHAR(40) NOT NULL, 
	value FLOAT NOT NULL, 
	label_en VARCHAR(80), 
	label_ar VARCHAR(80), 
	PRIMARY KEY (id), 
	UNIQUE (model, "key")
);


CREATE TABLE p2_nrv_tests (
	id INTEGER NOT NULL, 
	item_code VARCHAR(20) NOT NULL, 
	description VARCHAR(120), 
	qty FLOAT NOT NULL, 
	cost_unit BIGINT NOT NULL, 
	selling_price_unit BIGINT NOT NULL, 
	cost_to_sell_unit BIGINT, 
	PRIMARY KEY (id)
);


CREATE TABLE p2_project_forecast (
	id INTEGER NOT NULL, 
	project_code VARCHAR(12) NOT NULL, 
	cost_to_date BIGINT NOT NULL, 
	cost_to_complete BIGINT NOT NULL, 
	months_remaining INTEGER, 
	payment_delay_days INTEGER, 
	PRIMARY KEY (id)
);


CREATE TABLE p2_provisions (
	id INTEGER NOT NULL, 
	description VARCHAR(160) NOT NULL, 
	category VARCHAR(20) NOT NULL, 
	probability FLOAT NOT NULL, 
	best_estimate BIGINT NOT NULL, 
	years_to_settle FLOAT, 
	discount_rate FLOAT, 
	carried BIGINT, 
	PRIMARY KEY (id)
);


CREATE TABLE p2_schema_migrations (
	version VARCHAR(20) NOT NULL, 
	name VARCHAR(80), 
	applied_at DATETIME, 
	PRIMARY KEY (version)
);


CREATE TABLE p2_sessions (
	jti VARCHAR(40) NOT NULL, 
	username VARCHAR(50) NOT NULL, 
	created_at DATETIME, 
	last_seen DATETIME, 
	revoked BOOLEAN, 
	ip VARCHAR(45), 
	PRIMARY KEY (jti)
);


CREATE TABLE p2_temp_diffs (
	id INTEGER NOT NULL, 
	description VARCHAR(120) NOT NULL, 
	kind VARCHAR(8) NOT NULL, 
	carrying BIGINT NOT NULL, 
	tax_base BIGINT NOT NULL, 
	taxable_share FLOAT, 
	PRIMARY KEY (id)
);


CREATE TABLE p2_user_entity_access (
	id INTEGER NOT NULL, 
	username VARCHAR(50) NOT NULL, 
	entity_code VARCHAR(12) NOT NULL, 
	level VARCHAR(10), 
	PRIMARY KEY (id), 
	UNIQUE (username, entity_code)
);


CREATE TABLE p2_user_mfa (
	username VARCHAR(50) NOT NULL, 
	secret VARCHAR(64) NOT NULL, 
	enabled BOOLEAN, 
	last_counter INTEGER, 
	PRIMARY KEY (username)
);


CREATE TABLE p2_variation_orders (
	id INTEGER NOT NULL, 
	project_code VARCHAR(12) NOT NULL, 
	no VARCHAR(12) NOT NULL, 
	description VARCHAR(160), 
	value BIGINT NOT NULL, 
	cost BIGINT, 
	status VARCHAR(10), 
	PRIMARY KEY (id)
);


CREATE TABLE p2_wht (
	id INTEGER NOT NULL, 
	date DATE NOT NULL, 
	payee VARCHAR(120) NOT NULL, 
	payment_type VARCHAR(30) NOT NULL, 
	gross BIGINT NOT NULL, 
	rate_pct FLOAT NOT NULL, 
	withheld BIGINT NOT NULL, 
	PRIMARY KEY (id)
);


CREATE TABLE p2_branches (
	id INTEGER NOT NULL, 
	entity_id INTEGER NOT NULL, 
	code VARCHAR(12) NOT NULL, 
	name_en VARCHAR(120) NOT NULL, 
	name_ar VARCHAR(120) NOT NULL, 
	city VARCHAR(40), 
	PRIMARY KEY (id), 
	FOREIGN KEY(entity_id) REFERENCES p2_entities (id), 
	UNIQUE (code)
);


CREATE TABLE p2_fx_open_items (
	id INTEGER NOT NULL, 
	entity_id INTEGER NOT NULL, 
	kind VARCHAR(6) NOT NULL, 
	ref VARCHAR(30) NOT NULL, 
	ccy VARCHAR(3) NOT NULL, 
	fc_amount BIGINT NOT NULL, 
	carrying_rate FLOAT NOT NULL, 
	date DATE NOT NULL, 
	settled BOOLEAN, 
	control_account VARCHAR(10) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(entity_id) REFERENCES p2_entities (id), 
	UNIQUE (ref)
);


CREATE TABLE p2_ifrs15_obligations (
	id INTEGER NOT NULL, 
	contract_id INTEGER NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	standalone_price BIGINT NOT NULL, 
	method VARCHAR(12) NOT NULL, 
	progress_pct FLOAT, 
	delivered BOOLEAN, 
	PRIMARY KEY (id), 
	FOREIGN KEY(contract_id) REFERENCES p2_ifrs15_contracts (id)
);


CREATE TABLE p2_period_locks (
	id INTEGER NOT NULL, 
	entity_id INTEGER NOT NULL, 
	year INTEGER NOT NULL, 
	month INTEGER NOT NULL, 
	locked_by VARCHAR(50), 
	PRIMARY KEY (id), 
	UNIQUE (entity_id, year, month), 
	FOREIGN KEY(entity_id) REFERENCES p2_entities (id)
);


CREATE TABLE p2_journals (
	id INTEGER NOT NULL, 
	entity_id INTEGER NOT NULL, 
	branch_id INTEGER, 
	ref VARCHAR(30) NOT NULL, 
	date DATE NOT NULL, 
	description VARCHAR(250) NOT NULL, 
	source VARCHAR(20), 
	ic_ref VARCHAR(30), 
	ic_partner_id INTEGER, 
	currency VARCHAR(3), 
	rate FLOAT, 
	created_by VARCHAR(50), 
	PRIMARY KEY (id), 
	FOREIGN KEY(entity_id) REFERENCES p2_entities (id), 
	FOREIGN KEY(branch_id) REFERENCES p2_branches (id), 
	UNIQUE (ref), 
	FOREIGN KEY(ic_partner_id) REFERENCES p2_entities (id)
);


CREATE TABLE p2_lines (
	id INTEGER NOT NULL, 
	journal_id INTEGER NOT NULL, 
	account VARCHAR(10) NOT NULL, 
	debit BIGINT NOT NULL, 
	credit BIGINT NOT NULL, 
	fc_amount BIGINT, 
	memo VARCHAR(200), 
	PRIMARY KEY (id), 
	FOREIGN KEY(journal_id) REFERENCES p2_journals (id)
);
