# FY2025 Dataset - How It Was Built

All FY2025 figures come from ~1,000 posted transactions created by `backend/app/seed.py`.
Nothing in the reports is hard-coded; the reconciliations (`python -m app.validate`) prove the
subledgers agree with the GL.

## Opening position (1 Jan 2025)

Opening trial balance: cash 500k, AR 2.0M (2024 invoices), inventory 600k, prepaids 150k,
PP&E cost 4.03M less accumulated depreciation 2.08M, AP 1.33M, accrued 255k, VAT payable 150k,
zakat payable 45k, loans 1.42M (Term Loan A 900k, Term Loan B 520k), share capital + reserve 2.0M.

## In-year activity

- 350 AR invoices and 350 AP bills across 8 customers, 19 suppliers and 5 projects, with 15% VAT.
- Collections and payments follow per-party terms plus randomized lags; payment runs on the 10th
  and 25th. Closing AR 2.4M and AP 1.45M are hit exactly by FIFO settlement planning.
- A **revolving Murabaha working-capital facility** (GL 2403) is drawn 1.45M in five draws
  (Feb-Nov) and fully repaid in four repayments (Sep-Dec), so the operating account never goes
  negative and the closing loan balance is unaffected. Facility profit is covered inside the
  booked finance costs (documented simplification).
- Quarterly VAT settlements pay the cumulative net position; quarters with a negative net carry
  the balance forward.
- Monthly payroll (direct + admin), recurring insurance and loan-profit entries, monthly
  depreciation run, inventory issues to projects, one asset disposal, quarterly facility fees.

## Documented plugs and simplifications

1. **Depreciation plug.** Nominal asset lives are scaled by a solved factor so opening-asset
   depreciation is ~277k, and one plug asset's salvage value is solved so total FY2025
   depreciation is exactly 300,000.00 SAR. Two additions carry cent-level salvage adjustments.
2. **Q4 VAT.** Selected Q4 transport/subcontract bill lines are treated as zero-rated/exempt so
   the closing net VAT payable is exactly 180,000.00 SAR, matching the target balance sheet.
   This is a fictional-data choice, not a tax position.
3. **Interest on the revolver** is not booked separately; it is inside the 250k finance-cost total.
4. **FY2024 comparatives** (KPI "previous" values) are demonstration inputs stored in
   `sample_data/fy2024_comparatives.csv`, not derived from an FY2024 ledger.

## Cash flow presentation

The cash-flow statement uses the indirect method and presents capex at cost (450k) with
recoverable input VAT inside operating activities; it reconciles exactly:
operating +900k, investing -450k, financing -100k, 500k -> 850k.
