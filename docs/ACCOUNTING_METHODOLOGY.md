# Accounting Methodology (v2.2.0)

## Ledger
Double entry. Money is stored as integer halalas and shown as SAR with 2 decimals. Only POSTED entries count in reports. Each entry must balance to the halala; a line carries a debit or a credit, never both.

## Unified posting (p4/posting.py)
1. Validate lines (balanced, accounts exist). 2. Reject a second live entry for the same source and source reference. 3. Reject a posting date in a locked period. 4. Convert foreign currency at the supplied rate; any rounding difference is absorbed on the largest line so the entry balances. 5. Entries up to `ALFA_AUTO_POST_LIMIT` post automatically; larger ones are SUBMITTED and need a different user with an approving role. 6. Reversal creates a mirror entry linked to the original. 7. `trace` returns the entry, its source and the audit events.

## VAT reconciliation
Three layers are reported separately: opening balances, FY activity (documents against the GL after settlements), and the closing position. FY2025 activity reconciles to the halala. The opening layer carries a difference that is shown as an open item.

## Costing
Process costing with normal and abnormal loss, standard cost variances (price, usage, efficiency, rate), work in progress (weighted average), contract (IPC) with retention and advance recovery, catering cost per meal, break-even. Production orders post material, labor and overhead to inventory (Dr 1304, Cr 1303, 2103, 5106).

## Tax (see limits)
VAT return from posted entries. WHT = gross x configured rate by payment type and residency. Zakat = adjusted net income x configured rate plus schedule review. **All configured rates are UNVERIFIED until a person records verification in the rate register**; output shows the status.

## IFRS calculators
Mechanics only: IFRS 16 PV of lease payments at the incremental rate; IFRS 9 effective interest rate and ECL (matrix, PD/LGD/EAD, staging); IAS 2 lower of cost and NRV; IAS 7 indirect method with reconciliation to the cash movement; IAS 10 classification; IAS 16 revaluation surplus rules; IAS 21 monetary item translation; IAS 12/36/37 as implemented in p2. This is not a claim of full IFRS compliance.

## Valuation
CAPM = rf + beta x ERP + premiums. DCF = PV of cash flows + Gordon terminal value, with mid-year option. Inputs are assumptions supplied by the analyst and are labelled that way.

## Treasury
Current portion of debt = drawn amounts of non-guarantee facilities maturing within 12 months of the balance sheet date. DSCR uses cash flow available for debt service = 70% of EBITDA (assumption, labelled in output).
