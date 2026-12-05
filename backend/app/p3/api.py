"""v2.1.0 API under /api/p3. Reuses the Phase 2 JWT/session auth and role permissions."""
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from ..db import get_session
from ..p2.api import Authed, need
from . import advisory, dw, kpi, security3, tax

router = APIRouter(prefix="/api/p3", tags=["v2.1.0"])


@router.get("/kpis")
def kpis(year: int = 2025, u: Authed = Depends(need("p3.view")), s: Session = Depends(get_session)):
    f = kpi.figures(s, year)
    k = kpi.extended(f)
    return dict(year=year, figures=f, kpis=k, health=kpi.health_score(k), alerts=kpi.alerts_and_recommendations(k))


@router.get("/kpis/drill/{key}")
def drill(key: str, year: int = 2025, u: Authed = Depends(need("p3.view")), s: Session = Depends(get_session)):
    return kpi.drill_down(s, key, year)


@router.get("/advisory")
def advisory_list(u: Authed = Depends(need("p3.advisory"))):
    return [dict(key=k, title_en=v[0], title_ar=v[1]) for k, v in advisory.REPORTS.items()]


@router.get("/advisory/{key}/export")
def advisory_export(key: str, fmt: str = Query("pdf"), lang: str = Query("ar"), year: int = 2025,
                    u: Authed = Depends(need("p3.advisory")), s: Session = Depends(get_session)):
    try:
        data, mime = advisory.export(s, key, fmt, lang, year)
    except KeyError:
        raise HTTPException(404, "Unknown report")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{key}_{lang}.{fmt}"'})


@router.get("/security/audit-chain")
def audit_chain(u: Authed = Depends(need("p3.audit")), s: Session = Depends(get_session)):
    return security3.verify_events(s)


@router.get("/security/duplicate-postings")
def dups(u: Authed = Depends(need("p3.audit")), s: Session = Depends(get_session)):
    return security3.duplicate_postings(s)


@router.get("/tax/unverified-rates")
def unverified(u: Authed = Depends(need("p3.view")), s: Session = Depends(get_session)):
    return [dict(key=r.key if hasattr(r, "key") else str(r)) for r in tax.unverified_rates(s)]


@router.get("/tax/zatca-status")
def zatca(u: Authed = Depends(need("p3.view")), s: Session = Depends(get_session)):
    return tax.connection_status(s)


@router.post("/dw/refresh")
def dw_refresh(u: Authed = Depends(need("p3.admin")), s: Session = Depends(get_session)):
    return dw.run_etl(s)
