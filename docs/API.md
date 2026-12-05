# API - Phase 2

Phase 2 endpoints are mounted under `/api/p2` (router in `app/p2/api.py`). Phase 1 endpoints
are unchanged. All endpoints require authentication; write endpoints require the matching
permission (`SYSTEM_ADMIN` has all). Responses for reports follow the shared shape:

```json
{"key": "...", "group": "...", "title_en": "...", "title_ar": "...",
 "columns": [{"key": "...", "en": "...", "ar": "...", "fmt": "money|int|text|date|pct"}],
 "rows": [...], "meta": {...}}
```

Every report endpoint accepts `?format=xlsx` or `?format=pdf` for export.

## Endpoint groups

- `GET /api/p2/group/entities`, `/group/trial-balance?entity=`, `/group/consolidated/is`,
  `/group/consolidated/bs`, `/group/eliminations`, `/group/ic-reconciliation`
- `GET /api/p2/fx/rates`, `POST /api/p2/fx/rates`, `/fx/translation`, `/fx/revaluation`
- `GET /api/p2/ifrs/{ifrs15,ifrs16,ias16,ias36,ias12,ias37}` - engine outputs and journals
- `GET/PUT /api/p2/modeling/assumptions`, `POST /api/p2/modeling/projection`, `/dcf`,
  `/scenarios`, `/sensitivity`, `/monte-carlo`
- `GET /api/p2/corpfin/{capex,financing,dividends,valuation}`
- `GET /api/p2/contracting/{contracts,wip,billings}`
- `GET /api/p2/catering/{orders,camps,packages,profitability}`
- `GET /api/p2/treasury/{accounts,liquidity,facilities,covenants,forecast,stress,alerts}`
- `GET /api/p2/compliance/{vat-return,vat-reconciliation,zakat,wht,gosi,saudization,zatca-readiness}`
- `GET /api/p2/reports` - 51-report registry; `GET /api/p2/reports/{key}` - run a report
- `POST /api/p2/cfo/ask` - CFO assistant (9 Phase 2 intents + Phase 1 fallback)
- Security: `POST /api/p2/security/mfa/setup|verify`, `GET/DELETE /api/p2/security/sessions`,
  `GET /api/p2/security/approvals`, `POST /api/p2/security/approvals/{id}/decide`,
  `POST /api/p2/security/backup`, `GET /api/p2/security/backup/verify`

The OpenAPI schema at `/openapi.json` lists exact parameters.
