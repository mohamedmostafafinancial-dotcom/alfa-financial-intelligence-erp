"""Enterprise security: password policy, TOTP MFA (RFC 6238), lockout, server-side sessions with idle
timeout and revocation, API rate limiting, segregation of duties, approval workflows, backup/recovery."""
import base64
import hashlib
import hmac
import os
import re
import secrets
import shutil
import sqlite3
import struct
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta

from sqlalchemy import func, select

from .. import models as m
from ..accounting import audit
from ..security import PERMISSIONS, can, make_token_jti, verify_password
from . import models as p

LOCKOUT_FAILS = 5
LOCKOUT_MINUTES = 15
SESSION_IDLE_MINUTES = int(os.getenv("SESSION_IDLE_MINUTES", "30"))
SESSION_MAX_HOURS = 12


class SecurityError(Exception):
    pass


# ---- password policy --------------------------------------------------------------------------------------------
def password_issues(pw: str) -> list:
    out = []
    if len(pw) < 10:
        out.append("at least 10 characters")
    if not re.search(r"[a-z]", pw): out.append("a lowercase letter")
    if not re.search(r"[A-Z]", pw): out.append("an uppercase letter")
    if not re.search(r"\d", pw): out.append("a digit")
    if not re.search(r"[^\w\s]", pw): out.append("a symbol")
    return out


# ---- TOTP -------------------------------------------------------------------------------------------------------------
def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def hotp(secret: str, counter: int, digits: int = 6) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    h = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    code = (struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


def totp(secret: str, at: float = None, step: int = 30) -> str:
    return hotp(secret, int((at if at is not None else time.time()) // step))


def verify_totp(session, username: str, code: str, at: float = None, window: int = 1) -> bool:
    row = session.get(p.UserMfa, username)
    if not row:
        return False
    now = int((at if at is not None else time.time()) // 30)
    for c in range(now - window, now + window + 1):
        if c > (row.last_counter or 0) and hmac.compare_digest(hotp(row.secret, c), str(code)):
            row.last_counter = c           # replay protection: a code is accepted once
            session.flush()
            return True
    return False


def mfa_enroll(session, username: str):
    sec = new_secret()
    row = session.get(p.UserMfa, username)
    if row:
        row.secret, row.enabled, row.last_counter = sec, False, 0
    else:
        session.add(p.UserMfa(username=username, secret=sec, enabled=False))
    session.flush()
    audit(session, username, "MFA_ENROLL", "User", username, {})
    return dict(secret=sec, otpauth=f"otpauth://totp/ALFA-ERP:{username}?secret={sec}&issuer=ALFA-ERP&digits=6&period=30")


def mfa_confirm(session, username: str, code: str, at: float = None) -> bool:
    row = session.get(p.UserMfa, username)
    if not row:
        raise SecurityError("MFA not enrolled")
    if verify_totp(session, username, code, at):
        row.enabled = True
        audit(session, username, "MFA_ENABLED", "User", username, {})
        session.flush()
        return True
    return False


# ---- login, lockout, sessions --------------------------------------------------------------------------------------------
def is_locked(session, username: str, now=None) -> bool:
    now = now or datetime.utcnow()
    since = now - timedelta(minutes=LOCKOUT_MINUTES)
    last_ok = session.execute(select(func.max(p.LoginAttempt.at)).where(p.LoginAttempt.username == username,
                                                                         p.LoginAttempt.success == True)).scalar()
    q = select(func.count(p.LoginAttempt.id)).where(p.LoginAttempt.username == username, p.LoginAttempt.success == False,
                                                    p.LoginAttempt.at >= since)
    if last_ok:
        q = q.where(p.LoginAttempt.at > last_ok)
    return (session.execute(q).scalar() or 0) >= LOCKOUT_FAILS


def secure_login(session, username: str, password: str, otp: str = None, ip: str = None):
    """Returns dict(token, user, mfa_required=False) or raises SecurityError(code)."""
    user = session.execute(select(m.User).where(m.User.username == username)).scalars().first()
    if is_locked(session, username):
        raise SecurityError("locked")
    if not user or not user.active or not verify_password(password, user.password_hash):
        session.add(p.LoginAttempt(username=username, success=False))
        session.commit()
        raise SecurityError("invalid")
    mfa = session.get(p.UserMfa, username)
    if mfa and mfa.enabled:
        if not otp:
            raise SecurityError("mfa_required")
        if not verify_totp(session, username, otp):
            session.add(p.LoginAttempt(username=username, success=False))
            session.commit()
            raise SecurityError("invalid_otp")
    session.add(p.LoginAttempt(username=username, success=True))
    jti = uuid.uuid4().hex
    session.add(p.AuthSession(jti=jti, username=username, ip=ip))
    audit(session, username, "LOGIN", "User", username, {"mfa": bool(mfa and mfa.enabled)})
    session.commit()
    return dict(token=make_token_jti(username, user.role, jti), user=user, jti=jti)


def check_session(session, jti: str, now=None) -> bool:
    now = now or datetime.utcnow()
    s = session.get(p.AuthSession, jti)
    if not s or s.revoked:
        return False
    if now - s.last_seen > timedelta(minutes=SESSION_IDLE_MINUTES) or now - s.created_at > timedelta(hours=SESSION_MAX_HOURS):
        s.revoked = True
        session.commit()
        return False
    s.last_seen = now
    session.commit()
    return True


def revoke_session(session, jti: str, by: str):
    s = session.get(p.AuthSession, jti)
    if s:
        s.revoked = True
        audit(session, by, "SESSION_REVOKE", "Session", jti, {"user": s.username})
        session.commit()
    return bool(s)


# ---- rate limiting -------------------------------------------------------------------------------------------------------------
class RateLimiter:
    """Sliding-window limiter, per key. In-memory (single process); use a shared store behind several workers."""
    def __init__(self, limit=int(os.getenv("RATE_LIMIT_PER_MIN", "300")), window=60.0):
        self.limit, self.window = limit, window
        self.hits = defaultdict(deque)

    def allow(self, key: str, now: float = None, limit: int = None) -> bool:
        now = time.monotonic() if now is None else now
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= (limit or self.limit):
            return False
        q.append(now)
        return True


limiter = RateLimiter()
login_limiter = RateLimiter(limit=int(os.getenv("LOGIN_RATE_LIMIT_PER_MIN", "20")))


# ---- segregation of duties ----------------------------------------------------------------------------------------------------
SOD_RULES = [("journal.create", "journal.approve", "Preparer must not approve"),
             ("journal.create", "journal.post", "Preparer must not post"),
             ("journal.approve", "journal.post", "Approver must not also post (four-eyes beyond creator)"),
             ("user.manage", "journal.post", "User administrator must not post"),
             ("user.manage", "journal.create", "User administrator must not prepare journals"),
             ("period.lock", "journal.create", "Period locker must not prepare journals")]


def sod_role_matrix():
    rows = []
    roles = sorted({r for v in PERMISSIONS.values() for r in v})
    for role in roles:
        conflicts = [desc for a, b, desc in SOD_RULES if can(role, a) and can(role, b)]
        rows.append(dict(role=role, conflicts=conflicts, count=len(conflicts),
                         mitigation="Engine blocks the same user from approving or posting an entry they created "
                                    "(see accounting.approve_entry / post_entry)" if conflicts else "-"))
    return rows


def sod_transaction_violations(session):
    """Posted journals where the same person created and approved/posted (system user excluded)."""
    rows = session.execute(select(m.JournalEntry.ref, m.JournalEntry.created_by, m.JournalEntry.approved_by, m.JournalEntry.posted_by)
                           .where(m.JournalEntry.status == "POSTED")).all()
    out = []
    for ref, c, a, ps in rows:
        if c in (None, "system", "seed"):
            continue
        if c == a or c == ps:
            out.append(dict(ref=ref, created_by=c, approved_by=a, posted_by=ps))
    return out


# ---- approval workflow --------------------------------------------------------------------------------------------------------------
APPROVAL_MATRIX = [(50_000, 1, ["CHIEF_ACCOUNTANT", "FINANCE_MANAGER"]), (500_000, 1, ["FINANCE_MANAGER"]),
                   (10 ** 12, 2, ["FINANCE_MANAGER", "CHIEF_ACCOUNTANT"])]


def required_for(amount):
    for lim, n, roles in APPROVAL_MATRIX:
        if float(amount) <= lim:
            return n, roles
    return 2, ["FINANCE_MANAGER"]


def request_approval(session, kind, description, amount, requested_by, payload=""):
    n, _ = required_for(amount)
    r = p.ApprovalRequest(kind=kind, description=description, amount=amount, requested_by=requested_by, required_levels=n, payload=payload)
    session.add(r)
    session.flush()
    audit(session, requested_by, "APPROVAL_REQUEST", "Approval", r.id, {"kind": kind, "amount": str(amount)})
    return r


def decide(session, req_id: int, user: str, role: str, approve: bool):
    r = session.get(p.ApprovalRequest, req_id)
    if not r or r.status != "PENDING":
        raise SecurityError("Request not found or already decided")
    if user == r.requested_by:
        raise SecurityError("Requester cannot decide their own request (segregation of duties)")
    _, roles = required_for(r.amount)
    if role not in roles:
        raise SecurityError(f"Role {role} cannot approve amounts of this size")
    done = [x for x in (r.approvals or "").split(",") if x]
    if any(x.split(":")[0] == user for x in done):
        raise SecurityError("This approver already decided")
    if not approve:
        r.status = "REJECTED"
        audit(session, user, "APPROVAL_REJECT", "Approval", r.id, {})
        session.flush()
        return r
    done.append(f"{user}:{role}")
    r.approvals = ",".join(done)
    if len(done) >= r.required_levels:
        r.status = "APPROVED"
    audit(session, user, "APPROVAL_APPROVE", "Approval", r.id, {"status": r.status})
    session.flush()
    return r


# ---- backup and recovery -------------------------------------------------------------------------------------------------------------
def _sqlite_path(url: str):
    return url.replace("sqlite:///", "", 1) if url.startswith("sqlite") else None


def table_counts(path):
    con = sqlite3.connect(path)
    try:
        tabs = [r[0] for r in con.execute("select name from sqlite_master where type='table' order by name")]
        return {t: con.execute(f'select count(*) from "{t}"').fetchone()[0] for t in tabs}
    finally:
        con.close()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def backup(database_url: str, dest_dir: str):
    path = _sqlite_path(database_url)
    if not path:
        return dict(supported=False, instructions="PostgreSQL: run pg_dump -Fc \"$DATABASE_URL\" > alfa_$(date +%F).dump. "
                                                    "This endpoint does not execute it. Restore with pg_restore into an empty database.")
    os.makedirs(dest_dir, exist_ok=True)
    out = os.path.join(dest_dir, f"alfa_backup_{datetime.utcnow():%Y%m%d_%H%M%S}.db")
    src = sqlite3.connect(path)
    dst = sqlite3.connect(out)
    try:
        src.backup(dst)
    finally:
        dst.close(); src.close()
    chk = sqlite3.connect(out)
    integrity = chk.execute("pragma integrity_check").fetchone()[0]
    chk.close()
    return dict(supported=True, file=out, sha256=sha256_file(out), integrity=integrity, tables=table_counts(out), bytes=os.path.getsize(out))


def verify_restore(backup_file: str, restore_to: str, live_path: str = None):
    """Restore into a separate file and prove it matches: integrity check plus per-table row counts and
    (when live_path is given) equality with the live database counts."""
    shutil.copyfile(backup_file, restore_to)
    con = sqlite3.connect(restore_to)
    integrity = con.execute("pragma integrity_check").fetchone()[0]
    con.close()
    counts = table_counts(restore_to)
    same = (counts == table_counts(live_path)) if live_path else None
    return dict(integrity=integrity, tables=len(counts), rows=sum(counts.values()), matches_live=same, restored_file=restore_to)
