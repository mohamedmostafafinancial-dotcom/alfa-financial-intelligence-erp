"""/api/p4: registry-driven module API, unified posting, integrity, VAT reconciliation, reporting center.
Permissions are enforced here on the server: p4.<module>.view / edit / approve."""
import io
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..accounting import AccountingError, audit
from ..db import get_session
from ..p2.api import Authed, current_user, need
from ..security import can
from . import integrity, mod_audit_cost_tax, mod_rest, posting, rbac, vat  # noqa: F401  (modules register themselves)
from .registry import MODULES, ValidationError, coerce, jsonable

router = APIRouter(prefix="/api/p4", tags=["v2.2.0"])


def _mod(key):
    if key not in MODULES:
        raise HTTPException(404, "Unknown module")
    return MODULES[key]


def _perm(u: Authed, key: str, level: str):
    if not can(u.role, "p4.%s.%s" % (key, level)):
        raise HTTPException(403, "Requires p4.%s.%s" % (key, level))


def _run(s: Session, fn, *a):
    try:
        out = fn(*a)
        s.commit()
        return jsonable(out)
    except ValidationError as e:
        s.rollback()
        raise HTTPException(400, str(e))
    except AccountingError as e:
        s.rollback()
        raise HTTPException(400, str(e))
    except IntegrityError:
        s.rollback()
        raise HTTPException(409, "Duplicate or invalid reference")


@router.get("/roles")
def roles(u: Authed = Depends(current_user)):
    return dict(roles=[dict(role=k, en=v[0], ar=v[1]) for k, v in rbac.ROLE_LABELS.items()], you=u.role)


@router.get("/modules")
def modules(u: Authed = Depends(current_user)):
    out = []
    for k, m_ in MODULES.items():
        if can(u.role, "p4.%s.view" % k):
            sp = m_.spec()
            sp["can_edit"] = can(u.role, "p4.%s.edit" % k)
            sp["can_approve"] = can(u.role, "p4.%s.approve" % k)
            out.append(sp)
    return out


@router.get("/{module}/dashboard")
def dashboard(module: str, u: Authed = Depends(current_user), s: Session = Depends(get_session)):
    _perm(u, module, "view")
    return _run(s, _mod(module).dashboard, s)


@router.get("/{module}/res/{resource}")
def list_res(module: str, resource: str, q: str = None, engagement_id: str = None, u: Authed = Depends(current_user), s: Session = Depends(get_session)):
    _perm(u, module, "view")
    r = next((x for x in _mod(module).resources if x.key == resource), None)
    if r is None:
        raise HTTPException(404, "Unknown resource")
    f = {"engagement_id": engagement_id} if engagement_id else {}
    return _run(s, r.list_fn, s, q, f)


@router.post("/{module}/res/{resource}")
def create_res(module: str, resource: str, body: dict, u: Authed = Depends(current_user), s: Session = Depends(get_session)):
    _perm(u, module, "edit")
    r = next((x for x in _mod(module).resources if x.key == resource), None)
    if r is None or r.create_fn is None:
        raise HTTPException(404, "Unknown or read-only resource")

    def go():
        data = coerce(r.fields, body)
        out = r.create_fn(s, u.username, data)
        audit(s, u.username, "P4_CREATE", "p4:%s.%s" % (module, resource), (out or {}).get("id", "") if isinstance(out, dict) else "",
              {k: str(v)[:80] for k, v in list(data.items())[:8]})
        return out
    return _run(s, go)


@router.post("/{module}/res/{resource}/{rid}/{action}")
def action_res(module: str, resource: str, rid: int, action: str, body: dict = None, u: Authed = Depends(current_user), s: Session = Depends(get_session)):
    r = next((x for x in _mod(module).resources if x.key == resource), None)
    a = next((x for x in (r.actions if r else []) if x.key == action), None)
    if a is None:
        raise HTTPException(404, "Unknown action")
    _perm(u, module, a.level)

    def go():
        data = coerce(a.fields, body or {})
        out = a.fn(s, u.username, rid, data)
        audit(s, u.username, "P4_" + action.upper(), "p4:%s.%s" % (module, resource), rid, {k: str(v)[:80] for k, v in list(data.items())[:8]})
        return out
    return _run(s, go)


@router.post("/{module}/calc/{key}")
def calc(module: str, key: str, body: dict = None, u: Authed = Depends(current_user), s: Session = Depends(get_session)):
    c = next((x for x in _mod(module).calcs if x.key == key), None)
    if c is None:
        raise HTTPException(404, "Unknown calculator")
    _perm(u, module, c.level)

    def go():
        data = coerce(c.fields, body or {})
        data["_user"] = u.username
        out = c.fn(s, data)
        if c.level != "view":
            audit(s, u.username, "P4_CALC_" + key.upper(), "p4:%s.calc" % module, key, {})
        return out
    return _run(s, go)


@router.get("/{module}/trail")
def trail(module: str, limit: int = 100, u: Authed = Depends(current_user), s: Session = Depends(get_session)):
    """Audit trail (hash-chained audit_log) filtered to this module's entities."""
    from sqlalchemy import select
    from ..models import AuditLog
    _perm(u, module, "view")
    rows = s.execute(select(AuditLog).where(AuditLog.entity.like("p4:%s.%%" % module)).order_by(AuditLog.id.desc()).limit(min(limit, 500))).scalars()
    return [dict(id=a.id, ts=a.ts.isoformat(), user=a.username, action=a.action, entity=a.entity, entity_id=a.entity_id, detail=a.detail) for a in rows]


def _table(module, s, key):
    m_ = _mod(module)
    for k, en, ar, fn in m_.exports:
        if k == key:
            return fn(s)
    # default: export a resource list
    r = next((x for x in m_.resources if x.key == key), None)
    if r is None:
        raise HTTPException(404, "Unknown export")
    rows = r.list_fn(s, None, {})
    if not rows:
        return ["empty"], []
    heads = [h for h in rows[0].keys()]
    return heads, [[str(jsonable(x.get(h, ""))) for h in heads] for x in rows]


@router.get("/{module}/export/{key}")
def export(module: str, key: str, fmt: str = Query("xlsx"), lang: str = "ar", u: Authed = Depends(current_user), s: Session = Depends(get_session)):
    _perm(u, module, "view")
    if not can(u.role, "export"):
        raise HTTPException(403, "Requires export")
    try:
        heads, rows = _table(module, s, key)
    except ValidationError as e:
        raise HTTPException(400, str(e))
    rep = dict(key=key, title_en="%s - %s" % (_mod(module).en, key), title_ar="%s - %s" % (_mod(module).ar, key),
               columns=[dict(key=h, en=str(h), ar=str(h), fmt="text") for h in heads], rows=[list(r) for r in rows], notes=[])
    from ..exports import to_excel, to_pdf
    try:
        if fmt == "xlsx":
            return Response(to_excel(rep), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            headers={"Content-Disposition": 'attachment; filename="%s_%s.xlsx"' % (module, key)})
        return Response(to_pdf(rep, lang), media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="%s_%s.pdf"' % (module, key)})
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, "Export failed: %s" % e)


# ---- unified posting -------------------------------------------------------------------------------------
class Line(BaseModel):
    account: str
    debit: float = 0
    credit: float = 0
    description: str = None


class PostIn(BaseModel):
    source: str
    source_ref: str
    date: date
    description: str
    lines: list
    currency: str = "SAR"
    rate: float = None


@router.post("/posting")
def post(body: PostIn, u: Authed = Depends(need("p4.posting.edit")), s: Session = Depends(get_session)):
    def go():
        e, st = posting.post_source(s, source=body.source, source_ref=body.source_ref, on=body.date, description=body.description,
                                    lines=body.lines, user=u.username, currency=body.currency, rate=body.rate)
        return dict(entry=e.ref, entry_id=e.id, status=st)
    return _run(s, go)


class ApproveIn(BaseModel):
    pass


@router.post("/posting/{entry_id}/approve")
def approve(entry_id: int, u: Authed = Depends(need("p4.posting.approve")), s: Session = Depends(get_session)):
    def go():
        e = posting.approve_and_post(s, entry_id, u.username, u.role)
        return dict(entry=e.ref, status=e.status)
    return _run(s, go)


class ReverseIn(BaseModel):
    reason: str


@router.post("/posting/{entry_id}/reverse")
def reverse(entry_id: int, body: ReverseIn, u: Authed = Depends(need("p4.posting.approve")), s: Session = Depends(get_session)):
    def go():
        n = posting.reverse(s, entry_id, u.username, body.reason)
        return dict(reversal=n.ref, status=n.status)
    return _run(s, go)


@router.get("/posting/{entry_id}/trace")
def trace(entry_id: int, u: Authed = Depends(need("p4.posting.view")), s: Session = Depends(get_session)):
    return _run(s, posting.trace, s, entry_id)


@router.post("/payroll/{period}")
def payroll(period: str, u: Authed = Depends(need("p4.posting.edit")), s: Session = Depends(get_session)):
    def go():
        r = posting.post_payroll(s, period=period, user=u.username)
        return dict(period=r.period, gross=r.gross, headcount=r.headcount, entry_id=r.entry_id, status=r.status)
    return _run(s, go)


@router.get("/integrity")
def integ(year: int = 2025, u: Authed = Depends(need("p4.reports.view")), s: Session = Depends(get_session)):
    return _run(s, integrity.run, s, year)


@router.get("/vat-reconciliation")
def vat_rec(upto: date = date(2025, 12, 31), u: Authed = Depends(need("p4.tax.view")), s: Session = Depends(get_session)):
    return _run(s, vat.vat_reconciliation, s, upto)


# ---- reporting center ------------------------------------------------------------------------------------
@router.get("/report-center")
def report_center(u: Authed = Depends(need("p4.reports.view"))):
    from .reportcenter import CATALOG
    return [dict(no=i + 1, key=k, en=en, ar=ar, source=src) for i, (k, en, ar, src) in enumerate(CATALOG)]


@router.get("/report-center/{key}")
def report_run(key: str, fmt: str = "json", lang: str = "ar", u: Authed = Depends(need("p4.reports.view")), s: Session = Depends(get_session)):
    from .reportcenter import run_report_center
    try:
        return run_report_center(s, key, fmt, lang)
    except KeyError:
        raise HTTPException(404, "Unknown report")
