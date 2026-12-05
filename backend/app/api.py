"""FastAPI application: JWT auth, RBAC, journal workflow, reports, KPIs,
scenarios, forecast, advisor, audit, exports and the reconciliation suite."""
from datetime import date
from decimal import Decimal

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .accounting import (AccountingError, approve_entry, create_entry, lock_period, post_entry,
                         reject_entry, reverse_entry, submit_entry)
from .advisor import answer as advisor_answer
from .db import get_session
from .exports import to_excel, to_pdf
from .forecast import thirteen_week_forecast, scenario_pl
from .kpis import compute_kpis
from .reports import REGISTRY, TITLES, run_report
from .security import can, decode_token, make_token, verify_password
from .validate import run_all

app = FastAPI(title="ALFA Financial Intelligence & ERP", version="2.2.0",
              description="Fictional demonstration ERP - ALFA Integrated Services Company. Not real data.")
import os as _os  # noqa: E402
_origins = [o.strip() for o in _os.getenv("ALFA_CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_methods=["GET", "POST", "PUT", "DELETE"],
                   allow_headers=["Authorization", "Content-Type"])

bearer = HTTPBearer(auto_error=False)


class Authed(BaseModel):
    username: str
    role: str


def current_user(creds: HTTPAuthorizationCredentials = Depends(bearer),
                 s: Session = Depends(get_session)) -> Authed:
    if not creds:
        raise HTTPException(401, "missing token")
    try:
        payload = decode_token(creds.credentials)
    except Exception:
        raise HTTPException(401, "invalid or expired token")
    user = s.execute(select(m.User).where(m.User.username == payload["sub"], m.User.active == True)).scalars().first()
    if not user:
        raise HTTPException(401, "unknown user")
    return Authed(username=user.username, role=user.role)


def need(permission: str):
    def checker(u: Authed = Depends(current_user)):
        if not can(u.role, permission):
            raise HTTPException(403, f"role {u.role} lacks permission {permission}")
        return u
    return checker


def _ser(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date,)):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: _ser(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_ser(x) for x in v]
    return v


# ---------------------------------------------------------------- auth
class LoginIn(BaseModel):
    username: str
    password: str


@app.post("/api/auth/login")
def login(body: LoginIn, s: Session = Depends(get_session)):
    user = s.execute(select(m.User).where(m.User.username == body.username)).scalars().first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "bad credentials")
    return {"token": make_token(user.username, user.role), "username": user.username,
            "full_name": user.full_name, "full_name_ar": user.full_name_ar, "role": user.role}


@app.get("/api/auth/me")
def me(u: Authed = Depends(current_user)):
    return u


# ---------------------------------------------------------------- reference data
@app.get("/api/accounts")
def accounts(s: Session = Depends(get_session), u: Authed = Depends(need("view"))):
    return [{"code": a.code, "name_en": a.name_en, "name_ar": a.name_ar, "type": a.type,
             "subtype": a.subtype, "active": a.active}
            for a in s.execute(select(m.Account).order_by(m.Account.code)).scalars()]


@app.get("/api/projects")
def projects(s: Session = Depends(get_session), u: Authed = Depends(need("view"))):
    return [{"code": p.code, "name_en": p.name_en, "name_ar": p.name_ar, "status": p.status}
            for p in s.execute(select(m.Project)).scalars()]


@app.get("/api/customers")
def customers(s: Session = Depends(get_session), u: Authed = Depends(need("view"))):
    return [{"code": c.code, "name_en": c.name_en, "name_ar": c.name_ar} for c in
            s.execute(select(m.Customer)).scalars()]


@app.get("/api/suppliers")
def suppliers(s: Session = Depends(get_session), u: Authed = Depends(need("view"))):
    return [{"code": c.code, "name_en": c.name_en, "name_ar": c.name_ar} for c in
            s.execute(select(m.Supplier)).scalars()]


# ---------------------------------------------------------------- reports / KPIs
@app.get("/api/reports")
def list_reports(u: Authed = Depends(need("view"))):
    return [{"key": k, "group": g, "title_en": en, "title_ar": ar} for k, (g, en, ar) in TITLES.items()]


@app.get("/api/reports/{key}")
def report(key: str, account: str = None, customer: str = None, supplier: str = None,
           s: Session = Depends(get_session), u: Authed = Depends(need("view"))):
    if key not in REGISTRY:
        raise HTTPException(404, "unknown report")
    params = {k: v for k, v in dict(account=account, customer=customer, supplier=supplier).items() if v}
    return _ser(run_report(s, key, **params))


@app.get("/api/reports/{key}/export.xlsx")
def report_xlsx(key: str, account: str = None, customer: str = None, supplier: str = None,
                s: Session = Depends(get_session), u: Authed = Depends(need("export"))):
    if key not in REGISTRY:
        raise HTTPException(404, "unknown report")
    params = {k: v for k, v in dict(account=account, customer=customer, supplier=supplier).items() if v}
    data = to_excel(run_report(s, key, **params))
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{key}-FY2025.xlsx"'})


@app.get("/api/reports/{key}/export.pdf")
def report_pdf(key: str, account: str = None, customer: str = None, supplier: str = None,
               lang: str = "ar", s: Session = Depends(get_session), u: Authed = Depends(need("export"))):
    if key not in REGISTRY:
        raise HTTPException(404, "unknown report")
    params = {k: v for k, v in dict(account=account, customer=customer, supplier=supplier).items() if v}
    data = to_pdf(run_report(s, key, **params), lang=lang)
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{key}-FY2025.pdf"'})


@app.get("/api/kpis")
def kpis(s: Session = Depends(get_session), u: Authed = Depends(need("view"))):
    return _ser(compute_kpis(s))


@app.get("/api/scenarios")
def scenarios(s: Session = Depends(get_session), u: Authed = Depends(need("view"))):
    return _ser(scenario_pl(s))


@app.get("/api/forecast/13-week")
def forecast(s: Session = Depends(get_session), u: Authed = Depends(need("view"))):
    return _ser(thirteen_week_forecast(s))


@app.get("/api/validate")
def validate(s: Session = Depends(get_session), u: Authed = Depends(need("audit.view"))):
    results = run_all(s)
    return _ser({"passed": sum(1 for r in results if r.ok), "total": len(results),
                 "results": [r._asdict() for r in results]})


# ---------------------------------------------------------------- journal workflow
class LineIn(BaseModel):
    account: str
    debit: float = 0
    credit: float = 0
    description: str = None
    cost_center: str = None


class EntryIn(BaseModel):
    date: date
    description: str
    lines: list[LineIn]


def _entry_json(e: m.JournalEntry):
    return {"ref": e.ref, "date": e.date.isoformat(), "description": e.description,
            "entry_type": e.entry_type, "source": e.source, "status": e.status,
            "total": float(e.total or 0), "created_by": e.created_by, "approved_by": e.approved_by,
            "lines": [{"account": l.account.code, "debit": float(l.debit), "credit": float(l.credit),
                       "description": l.description} for l in e.lines]}


@app.get("/api/journal")
def journal(status: str = None, limit: int = Query(50, le=500), offset: int = 0,
            s: Session = Depends(get_session), u: Authed = Depends(need("view"))):
    q = select(m.JournalEntry).order_by(m.JournalEntry.date.desc(), m.JournalEntry.id.desc())
    if status:
        q = q.where(m.JournalEntry.status == status)
    entries = s.execute(q.limit(limit).offset(offset)).scalars().all()
    return [_entry_json(e) for e in entries]


@app.post("/api/journal", status_code=201)
def journal_create(body: EntryIn, s: Session = Depends(get_session), u: Authed = Depends(need("journal.create"))):
    try:
        e = create_entry(s, date=body.date, description=body.description, user=u.username,
                         lines=[l.model_dump() for l in body.lines])
        s.commit()
    except AccountingError as exc:
        s.rollback()
        raise HTTPException(400, str(exc))
    return _entry_json(e)


def _transition(ref: str, action, permission: str, s: Session, u: Authed, pass_role: bool = False, **kw):
    e = s.execute(select(m.JournalEntry).where(m.JournalEntry.ref == ref)).scalars().first()
    if not e:
        raise HTTPException(404, "unknown entry")
    if pass_role:
        kw["role"] = u.role
    try:
        result = action(s, e, u.username, **kw) if kw else action(s, e, u.username)
        s.commit()
    except AccountingError as exc:
        s.rollback()
        raise HTTPException(400, str(exc))
    return _entry_json(result if isinstance(result, m.JournalEntry) else e)


@app.post("/api/journal/{ref}/submit")
def journal_submit(ref: str, s: Session = Depends(get_session), u: Authed = Depends(need("journal.submit"))):
    return _transition(ref, submit_entry, "journal.submit", s, u)


class RejectIn(BaseModel):
    reason: str = ""


@app.post("/api/journal/{ref}/approve")
def journal_approve(ref: str, s: Session = Depends(get_session), u: Authed = Depends(need("journal.approve"))):
    return _transition(ref, approve_entry, "journal.approve", s, u, pass_role=True)


@app.post("/api/journal/{ref}/reject")
def journal_reject(ref: str, body: RejectIn = None, s: Session = Depends(get_session),
                   u: Authed = Depends(need("journal.approve"))):
    return _transition(ref, reject_entry, "journal.approve", s, u, reason=(body.reason if body else ""))


@app.post("/api/journal/{ref}/post")
def journal_post(ref: str, s: Session = Depends(get_session), u: Authed = Depends(need("journal.post"))):
    return _transition(ref, post_entry, "journal.post", s, u)


class ReverseIn(BaseModel):
    reason: str = ""
    date: date = None


@app.post("/api/journal/{ref}/reverse")
def journal_reverse(ref: str, body: ReverseIn = None, s: Session = Depends(get_session),
                    u: Authed = Depends(need("journal.reverse"))):
    body = body or ReverseIn()
    return _transition(ref, reverse_entry, "journal.reverse", s, u, reason=body.reason, rev_date=body.date)


# ---------------------------------------------------------------- advisor & audit
class QuestionIn(BaseModel):
    question: str


@app.post("/api/advisor")
def advisor(body: QuestionIn, s: Session = Depends(get_session), u: Authed = Depends(need("view"))):
    return _ser(advisor_answer(s, body.question))


@app.get("/api/audit")
def audit(limit: int = Query(200, le=2000), s: Session = Depends(get_session),
          u: Authed = Depends(need("audit.view"))):
    from .accounting import verify_audit_chain
    rows = s.execute(select(m.AuditLog).order_by(m.AuditLog.id.desc()).limit(limit)).scalars().all()
    ok, broken = verify_audit_chain(s)
    return {"chain_valid": ok, "broken_at": broken,
            "entries": [{"id": a.id, "ts": a.ts.isoformat(), "username": a.username, "action": a.action,
                         "entity": a.entity, "entity_id": a.entity_id, "detail": a.detail} for a in rows]}


@app.get("/api/health")
def health():
    return {"status": "ok", "product": "ALFA Financial Intelligence & ERP (demonstration)"}


# ---- Phase 2 enterprise modules ---------------------------------------------------
from .p2.api import router as p2_router  # noqa: E402

app.include_router(p2_router)
from .p3.api import router as p3_router  # noqa: E402
app.include_router(p3_router)
from .p4.api import router as p4_router  # noqa: E402
app.include_router(p4_router)
