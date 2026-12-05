"""Phase 2 API router: enterprise reports, modeling center, CFO assistant, FX, IFRS,
approvals, enterprise security (MFA, sessions, backup) and schema migrations.

Mounted under /api/p2 by app.api. Auth reuses the Phase 1 JWT; when the token carries a jti
(Phase 2 secure login) the server-side session must still be active.
"""
import os
import tempfile
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import DATABASE_URL, get_session
from ..exports import to_excel, to_pdf
from ..security import can, decode_token
from . import cfo2, group, ifrs, migrate, modeling, reports, security2
from . import models as p

router = APIRouter(prefix="/api/p2", tags=["phase2"])
bearer = HTTPBearer(auto_error=False)


class Authed(BaseModel):
    username: str
    role: str


def current_user(creds: HTTPAuthorizationCredentials = Depends(bearer),
                 s: Session = Depends(get_session)) -> Authed:
    if not creds:
        raise HTTPException(401, "Missing token")
    try:
        payload = decode_token(creds.credentials)
    except Exception:
        raise HTTPException(401, "Invalid token")
    jti = payload.get("jti")
    if jti and not security2.check_session(s, jti):
        raise HTTPException(401, "Session expired or revoked")
    return Authed(username=payload["sub"], role=payload["role"])


def need(permission: str):
    def checker(u: Authed = Depends(current_user)):
        if not can(u.role, permission):
            raise HTTPException(403, f"Requires {permission}")
        return u
    return checker


def _ser(v):
    from decimal import Decimal
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date,)):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: _ser(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_ser(x) for x in v]
    return v


# ---- secure login (lockout + MFA + server-side session) -----------------------------------------------------------
class SecureLoginIn(BaseModel):
    username: str
    password: str
    otp: str = None


@router.post("/auth/login")
def secure_login(body: SecureLoginIn, s: Session = Depends(get_session)):
    try:
        out = security2.secure_login(s, body.username, body.password, otp=body.otp)
    except security2.SecurityError as e:
        code = str(e)
        if code == "mfa_required":
            raise HTTPException(401, "mfa_required")
        if code == "locked":
            raise HTTPException(423, "Account locked - try again later")
        raise HTTPException(401, "Invalid credentials")
    return dict(token=out["token"], username=out["user"].username, role=out["user"].role,
                name=out["user"].full_name, name_ar=out["user"].full_name_ar, mfa=True)


# ---- reports ----------------------------------------------------------------------------------------------------
@router.get("/reports")
def list_reports(u: Authed = Depends(need("view"))):
    return [dict(key=k, group=g, title_en=en, title_ar=ar) for k, (g, en, ar) in reports.TITLES.items()]


@router.get("/reports/{key}")
def get_report(key: str, entity: str = None, project: str = None,
               s: Session = Depends(get_session), u: Authed = Depends(need("group.view"))):
    if key not in reports.REGISTRY:
        raise HTTPException(404, "Unknown report")
    try:
        return _ser(reports.run_report(s, key, entity=entity or "ALFA", project=project))
    except KeyError as e:
        raise HTTPException(404, str(e))


@router.get("/reports/{key}/export.xlsx")
def report_xlsx(key: str, entity: str = None, project: str = None,
                s: Session = Depends(get_session), u: Authed = Depends(need("group.view"))):
    if key not in reports.REGISTRY:
        raise HTTPException(404, "Unknown report")
    r = reports.run_report(s, key, entity=entity or "ALFA", project=project)
    return Response(to_excel(r), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{key}.xlsx"'})


@router.get("/reports/{key}/export.pdf")
def report_pdf(key: str, entity: str = None, project: str = None, lang: str = "ar",
               s: Session = Depends(get_session), u: Authed = Depends(need("group.view"))):
    if key not in reports.REGISTRY:
        raise HTTPException(404, "Unknown report")
    r = reports.run_report(s, key, entity=entity or "ALFA", project=project)
    return Response(to_pdf(r, lang=lang), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{key}.pdf"'})


# ---- group / entities -------------------------------------------------------------------------------------------
@router.get("/entities")
def list_entities(s: Session = Depends(get_session), u: Authed = Depends(need("group.view"))):
    allowed = {e.code for e in group.allowed_entities(s, u.username, u.role)}
    return [dict(code=e.code, name_en=e.name_en, name_ar=e.name_ar, currency=e.functional_ccy,
                 ownership_pct=e.ownership_pct, is_parent=e.is_parent,
                 permitted=e.code in allowed) for e in group.entities(s)]


@router.get("/group/consolidation")
def consolidation(s: Session = Depends(get_session), u: Authed = Depends(need("group.consolidate"))):
    return _ser(group.consolidate(s, date(2025, 12, 31)))


@router.get("/group/ic-reconciliation")
def ic_recon(s: Session = Depends(get_session), u: Authed = Depends(need("group.view"))):
    return _ser(group.ic_reconciliation(s, date(2025, 12, 31)))


# ---- modeling center --------------------------------------------------------------------------------------------
@router.get("/modeling/assumptions")
def get_assumptions(model: str = "three_statement", s: Session = Depends(get_session),
                    u: Authed = Depends(need("view"))):
    return dict(model=model, values=modeling.assumptions(s, model),
                editable=can(u.role, "model.edit"))


class AssumptionsIn(BaseModel):
    model: str = "three_statement"
    values: dict


@router.put("/modeling/assumptions")
def put_assumptions(body: AssumptionsIn, s: Session = Depends(get_session),
                    u: Authed = Depends(need("model.edit"))):
    try:
        modeling.set_assumptions(s, body.model, body.values)
        s.commit()
    except ValueError as e:
        raise HTTPException(400, str(e))
    return dict(model=body.model, values=modeling.assumptions(s, body.model), updated_by=u.username)


@router.get("/modeling/run")
def run_model(s: Session = Depends(get_session), u: Authed = Depends(need("view"))):
    return _ser(modeling.run_model(s))


# ---- CFO assistant ----------------------------------------------------------------------------------------------
class QuestionIn(BaseModel):
    question: str


@router.post("/cfo/ask")
def cfo_ask(body: QuestionIn, s: Session = Depends(get_session), u: Authed = Depends(need("view"))):
    return _ser(cfo2.answer(s, body.question))


# ---- IFRS engine ------------------------------------------------------------------------------------------------
@router.post("/ifrs/run")
def ifrs_run(s: Session = Depends(get_session), u: Authed = Depends(need("ifrs.run"))):
    out = ifrs.run_all(s, date(2026, 12,31), user=u.username)
    s.commit()
    return _ser(out)


@router.get("/ifrs/policies")
def ifrs_policies(s: Session = Depends(get_session), u: Authed = Depends(need("view"))):
    return [dict(standard=r.standard, key=r.key, value=r.value)
            for r in s.execute(select(p.IfrsPolicy)).scalars()]


# ---- enterprise security ------------------------------------------------------------------------------------------
class MfaConfirmIn(BaseModel):
    code: str


@router.post("/security/mfa/enroll")
def mfa_enroll(s: Session = Depends(get_session), u: Authed = Depends(current_user)):
    out = security2.mfa_enroll(s, u.username)
    s.commit()
    return out


@router.post("/security/mfa/confirm")
def mfa_confirm(body: MfaConfirmIn, s: Session = Depends(get_session), u: Authed = Depends(current_user)):
    if not security2.mfa_confirm(s, u.username, body.code):
        raise HTTPException(400, "Invalid code")
    s.commit()
    return dict(enabled=True, username=u.username)


@router.get("/security/sessions")
def sessions(s: Session = Depends(get_session), u: Authed = Depends(need("session.manage"))):
    return [dict(jti=a.jti, username=a.username, created_at=str(a.created_at),
                 last_seen=str(a.last_seen), revoked=a.revoked)
            for a in s.execute(select(p.AuthSession)).scalars()]


@router.delete("/security/sessions/{jti}")
def revoke(jti: str, s: Session = Depends(get_session), u: Authed = Depends(need("session.manage"))):
    security2.revoke_session(s, jti, by=u.username)
    s.commit()
    return dict(revoked=jti, by=u.username)


@router.post("/security/backup")
def backup(s: Session = Depends(get_session), u: Authed = Depends(need("backup.run"))):
    dest = os.getenv("BACKUP_DIR", tempfile.gettempdir())
    return _ser(security2.backup(DATABASE_URL, dest))


# ---- approvals ----------------------------------------------------------------------------------------------------
class ApprovalIn(BaseModel):
    kind: str
    description: str = ""
    amount: float = 0
    payload: str = ""


class DecisionIn(BaseModel):
    approve: bool


@router.get("/approvals")
def approvals(status: str = None, s: Session = Depends(get_session),
              u: Authed = Depends(need("view"))):
    q = select(p.ApprovalRequest).order_by(p.ApprovalRequest.created_at.desc())
    if status:
        q = q.where(p.ApprovalRequest.status == status)
    return [dict(id=r.id, kind=r.kind, description=r.description, amount=float(r.amount or 0),
                 requested_by=r.requested_by, status=r.status, approvals=r.approvals,
                 required_levels=r.required_levels, created_at=str(r.created_at))
            for r in s.execute(q).scalars()]


@router.post("/approvals")
def request(body: ApprovalIn, s: Session = Depends(get_session),
            u: Authed = Depends(need("approval.request"))):
    r = security2.request_approval(s, body.kind, body.description, body.amount, u.username, body.payload)
    s.commit()
    return dict(id=r.id, status=r.status, required_levels=r.required_levels)


@router.post("/approvals/{req_id}/decide")
def decide(req_id: int, body: DecisionIn, s: Session = Depends(get_session),
           u: Authed = Depends(need("approval.decide"))):
    try:
        r = security2.decide(s, req_id, u.username, u.role, body.approve)
        s.commit()
    except security2.SecurityError as e:
        raise HTTPException(400, str(e))
    return dict(id=r.id, status=r.status, approvals=r.approvals)


# ---- schema migrations --------------------------------------------------------------------------------------------
@router.get("/migrations")
def migrations(s: Session = Depends(get_session), u: Authed = Depends(need("view"))):
    return migrate.status(s)


@router.post("/migrations/apply")
def apply_migrations(s: Session = Depends(get_session), u: Authed = Depends(need("backup.run"))):
    out = migrate.apply(s)
    s.commit()
    return out
