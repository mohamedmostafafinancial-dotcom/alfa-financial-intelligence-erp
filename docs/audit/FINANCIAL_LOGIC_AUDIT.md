# Financial Logic Audit
- Trial balance and journals balance on the seed (unbalanced-entry check returns none).
- VAT reconciliation difference on the seed, pre-existing: output VAT subledger 2,060,869.58 vs GL 1,950,000.00 (diff 110,869.58); input VAT 1,317,955.77 vs GL 1,144,477.50 (diff 173,478.27). The opening documents carry VAT of 260,869.58 across 11 AR invoices, the likely cause. Not silently corrected; it is surfaced by the new VAT exception report.
- Duplicate-posting check was first keyed too loosely and flagged legitimate monthly recurring entries; now keyed on source, source_ref and date.
- Tax and WHT rates in v2.1.0 are seeded as UNVERIFIED defaults with source notes. The user must verify them before use.

> v2.2.0: superseded by the full audit in [V2_2_AUDIT_REPORT.md](../V2_2_AUDIT_REPORT.md).
