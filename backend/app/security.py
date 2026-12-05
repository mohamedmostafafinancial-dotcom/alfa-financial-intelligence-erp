"""Authentication, password hashing and role-based permissions."""
import os
from datetime import datetime, timedelta

import bcrypt
import jwt

SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-secret-change-me")
if os.getenv("ALFA_ENV") == "production" and (SECRET_KEY == "dev-only-secret-change-me" or len(SECRET_KEY) < 32):
    raise RuntimeError("ALFA_ENV=production requires SECRET_KEY (32+ characters) to be set")
ALGO = "HS256"
TOKEN_HOURS = int(os.getenv("TOKEN_HOURS", "12"))

# permission -> roles allowed
PERMISSIONS = {
    "view": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "CHIEF_ACCOUNTANT", "ACCOUNTANT", "COST_CONTROLLER",
             "INTERNAL_AUDITOR", "EXECUTIVE"],
    "journal.create": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "CHIEF_ACCOUNTANT", "ACCOUNTANT"],
    "journal.submit": ["FINANCE_MANAGER", "CHIEF_ACCOUNTANT", "ACCOUNTANT"],
    "journal.approve": ["FINANCE_MANAGER", "CHIEF_ACCOUNTANT"],
    "journal.post": ["FINANCE_MANAGER", "CHIEF_ACCOUNTANT"],
    "journal.reverse": ["FINANCE_MANAGER", "CHIEF_ACCOUNTANT"],
    "document.create": ["FINANCE_MANAGER", "CHIEF_ACCOUNTANT", "ACCOUNTANT"],
    "period.lock": ["FINANCE_MANAGER"],
    "budget.edit": ["FINANCE_MANAGER", "COST_CONTROLLER"],
    "scenario.edit": ["FINANCE_MANAGER", "EXECUTIVE", "COST_CONTROLLER"],
    "audit.view": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "INTERNAL_AUDITOR", "EXECUTIVE"],
    "user.manage": ["SYSTEM_ADMIN"],
    "export": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "CHIEF_ACCOUNTANT", "ACCOUNTANT", "COST_CONTROLLER",
               "INTERNAL_AUDITOR", "EXECUTIVE"],
}


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=10)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def make_token(username: str, role: str) -> str:
    payload = {"sub": username, "role": role, "exp": datetime.utcnow() + timedelta(hours=TOKEN_HOURS)}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGO)


def decode_token(token: str) -> dict:
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGO])


def can(role: str, permission: str) -> bool:
    return role in PERMISSIONS.get(permission, [])

# ---- Phase 2 permissions ------------------------------------------------------------------------------------------
PERMISSIONS.update({
    "group.view": PERMISSIONS["view"],
    "group.post": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "CHIEF_ACCOUNTANT", "ACCOUNTANT"],
    "group.consolidate": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "CHIEF_ACCOUNTANT", "EXECUTIVE", "INTERNAL_AUDITOR"],
    "fx.edit": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "CHIEF_ACCOUNTANT"],
    "policy.edit": ["SYSTEM_ADMIN", "FINANCE_MANAGER"],
    "model.edit": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "EXECUTIVE", "COST_CONTROLLER"],
    "ifrs.run": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "CHIEF_ACCOUNTANT"],
    "backup.run": ["SYSTEM_ADMIN", "FINANCE_MANAGER"],
    "approval.request": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "CHIEF_ACCOUNTANT", "ACCOUNTANT", "COST_CONTROLLER"],
    "approval.decide": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "CHIEF_ACCOUNTANT"],
    "session.manage": ["SYSTEM_ADMIN", "FINANCE_MANAGER"],
})


def make_token_jti(username: str, role: str, jti: str, hours: int = None) -> str:
    payload = {"sub": username, "role": role, "jti": jti,
               "exp": datetime.utcnow() + timedelta(hours=hours or TOKEN_HOURS)}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGO)

# ---- Phase 3 (v2.1.0) permissions ---------------------------------------------------------------------------------
PERMISSIONS.update({
    "p3.view": PERMISSIONS["view"],
    "p3.advisory": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "CHIEF_ACCOUNTANT", "EXECUTIVE", "INTERNAL_AUDITOR"],
    "p3.audit": ["SYSTEM_ADMIN", "INTERNAL_AUDITOR", "FINANCE_MANAGER"],
    "p3.admin": ["SYSTEM_ADMIN"],
    "p3.approve": ["SYSTEM_ADMIN", "FINANCE_MANAGER", "EXECUTIVE"],
})
