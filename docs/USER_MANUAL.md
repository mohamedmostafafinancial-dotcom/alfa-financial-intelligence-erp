# User Manual - Phase 2

Sign in with a demo user (see README; the password is whatever `ALFA_DEMO_PASSWORD` was set to when seeding). The top navigation gains three
entries: **Enterprise Reports / تقارير المؤسسة**, **Modeling Center / مركز النمذجة**, and
**Security / الأمان**. The EN/عربي button switches the whole UI between English (LTR) and
Arabic (RTL).

## Enterprise Reports

Ten module tabs: Group, Multi-Currency, IFRS, Modeling, Corporate Finance, Contracting,
Catering, Treasury, Compliance, Security. Each tab lists its reports on the side; select one
to view it. Every report has **Export Excel** and **Export PDF** buttons. Consolidated
statements cover FY2025; the intercompany reconciliation shows one deliberate 5,000 SAR
difference (IC-002) as an exception example.

## Modeling Center

Edit assumptions (growth, margins, WACC, payout, ...; blank fields mean "auto-derived from
actuals") and save. The page shows the 5-year projection (revenue, EBITDA, net income,
CFO/CFI/CFF), DCF enterprise and equity value, scenario comparison, sensitivity table and the
seeded Monte Carlo distribution.

## Security

- **MFA**: enroll a TOTP secret, verify with a current code (codes are single-use).
- **Sessions**: list and revoke active sessions.
- **Approvals**: review and decide pending approval requests.
- **Backup**: create a database backup and verify an existing one.

## CFO Assistant

The assistant answers the Phase 1 questions plus liquidity, covenants, FX exposure, Zakat,
contracting WIP, catering profitability, runway, DSCR and NCI - in Arabic or English.

## Notes

- All data is fictional; FX rates are configurable demo values.
- ZATCA screens show readiness status only; there is no live ZATCA connection.
