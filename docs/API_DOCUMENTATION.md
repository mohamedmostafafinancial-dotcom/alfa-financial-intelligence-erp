# API Documentation (v2.1.0 additions)
Auth: `POST /api/p2/auth/login` returns a bearer token. All endpoints below require it.
| Method | Path | Permission |
|---|---|---|
| GET | /api/p3/kpis?year= | p3.view |
| GET | /api/p3/kpis/drill/{key}?year= | p3.view |
| GET | /api/p3/advisory | p3.advisory |
| GET | /api/p3/advisory/{key}/export?fmt=pdf|xlsx|docx&lang=ar|en&year= | p3.advisory |
| GET | /api/p3/security/audit-chain | p3.audit |
| GET | /api/p3/security/duplicate-postings | p3.audit |
| GET | /api/p3/tax/unverified-rates | p3.view |
| GET | /api/p3/tax/zatca-status | p3.view |
| POST | /api/p3/dw/refresh | p3.admin |
Advisory keys: financial_performance, financial_position, cash_flow, working_capital, cost_structure, profitability, budget_variance, financial_risk, business_valuation, restructuring, turnaround, investment_feasibility. Other p3 engines (audit, costing, control, FP&A, valuation, IFRS 3) are Python modules; HTTP endpoints for them are not yet exposed.
