"""v2.2.0 role model. Seven roles already existed; three are added (TREASURY_OFFICER, TAX_SPECIALIST,
FINANCIAL_ANALYST). Permissions are enforced by the API dependency `need()` on the server."""
from ..security import PERMISSIONS

ROLE_LABELS = {
    "SYSTEM_ADMIN": ("Super Administrator", "مدير النظام الأعلى"),
    "FINANCE_MANAGER": ("Finance Manager", "المدير المالي"),
    "CHIEF_ACCOUNTANT": ("Chief Accountant", "كبير المحاسبين"),
    "ACCOUNTANT": ("Accountant", "محاسب"),
    "INTERNAL_AUDITOR": ("Auditor", "مراجع"),
    "COST_CONTROLLER": ("Cost Accountant", "محاسب تكاليف"),
    "TREASURY_OFFICER": ("Treasury Officer", "مسؤول الخزينة"),
    "TAX_SPECIALIST": ("Tax Specialist", "أخصائي ضرائب"),
    "FINANCIAL_ANALYST": ("Financial Analyst", "محلل مالي"),
    "EXECUTIVE": ("Read-Only Executive", "تنفيذي (قراءة فقط)"),
}
ALL = list(ROLE_LABELS)
MGMT = ["SYSTEM_ADMIN", "FINANCE_MANAGER"]

# module -> (view roles, edit roles, approve roles)
MODULE_ACCESS = {
    "audit":    (["INTERNAL_AUDITOR", "CHIEF_ACCOUNTANT", "EXECUTIVE"] + MGMT, ["INTERNAL_AUDITOR", "FINANCE_MANAGER", "SYSTEM_ADMIN"], ["FINANCE_MANAGER", "INTERNAL_AUDITOR"]),
    "costing":  (["COST_CONTROLLER", "CHIEF_ACCOUNTANT", "ACCOUNTANT", "FINANCIAL_ANALYST", "INTERNAL_AUDITOR", "EXECUTIVE"] + MGMT, ["COST_CONTROLLER", "CHIEF_ACCOUNTANT", "FINANCE_MANAGER", "SYSTEM_ADMIN"], ["FINANCE_MANAGER", "CHIEF_ACCOUNTANT"]),
    "tax":      (["TAX_SPECIALIST", "CHIEF_ACCOUNTANT", "ACCOUNTANT", "INTERNAL_AUDITOR", "EXECUTIVE"] + MGMT, ["TAX_SPECIALIST", "CHIEF_ACCOUNTANT", "FINANCE_MANAGER", "SYSTEM_ADMIN"], ["FINANCE_MANAGER", "CHIEF_ACCOUNTANT"]),
    "control":  (["CHIEF_ACCOUNTANT", "ACCOUNTANT", "TREASURY_OFFICER", "INTERNAL_AUDITOR", "EXECUTIVE"] + MGMT, ["ACCOUNTANT", "CHIEF_ACCOUNTANT", "TREASURY_OFFICER", "FINANCE_MANAGER", "SYSTEM_ADMIN"], ["FINANCE_MANAGER", "CHIEF_ACCOUNTANT"]),
    "fpa":      (["FINANCIAL_ANALYST", "COST_CONTROLLER", "CHIEF_ACCOUNTANT", "EXECUTIVE", "INTERNAL_AUDITOR"] + MGMT, ["FINANCIAL_ANALYST", "COST_CONTROLLER", "FINANCE_MANAGER", "SYSTEM_ADMIN"], ["FINANCE_MANAGER", "EXECUTIVE"]),
    "cfo":      (ALL, [], []),
    "ifrs":     (["CHIEF_ACCOUNTANT", "ACCOUNTANT", "TAX_SPECIALIST", "INTERNAL_AUDITOR", "FINANCIAL_ANALYST", "EXECUTIVE"] + MGMT, ["CHIEF_ACCOUNTANT", "FINANCE_MANAGER", "SYSTEM_ADMIN"], ["FINANCE_MANAGER", "INTERNAL_AUDITOR"]),
    "valuation": (["FINANCIAL_ANALYST", "CHIEF_ACCOUNTANT", "EXECUTIVE", "INTERNAL_AUDITOR"] + MGMT, ["FINANCIAL_ANALYST", "FINANCE_MANAGER", "SYSTEM_ADMIN"], ["FINANCE_MANAGER"]),
    "advisory": (["FINANCIAL_ANALYST", "CHIEF_ACCOUNTANT", "EXECUTIVE", "INTERNAL_AUDITOR"] + MGMT, ["FINANCIAL_ANALYST", "FINANCE_MANAGER", "SYSTEM_ADMIN"], ["FINANCE_MANAGER"]),
    "group":    (["CHIEF_ACCOUNTANT", "FINANCIAL_ANALYST", "INTERNAL_AUDITOR", "EXECUTIVE", "TREASURY_OFFICER"] + MGMT, ["CHIEF_ACCOUNTANT", "FINANCE_MANAGER", "SYSTEM_ADMIN"], ["FINANCE_MANAGER"]),
    "treasury": (["TREASURY_OFFICER", "CHIEF_ACCOUNTANT", "FINANCIAL_ANALYST", "INTERNAL_AUDITOR", "EXECUTIVE"] + MGMT, ["TREASURY_OFFICER", "FINANCE_MANAGER", "SYSTEM_ADMIN"], ["FINANCE_MANAGER"]),
    "dw":       (["FINANCIAL_ANALYST", "CHIEF_ACCOUNTANT", "INTERNAL_AUDITOR", "EXECUTIVE"] + MGMT, ["SYSTEM_ADMIN", "FINANCE_MANAGER"], ["SYSTEM_ADMIN"]),
    "posting":  (["CHIEF_ACCOUNTANT", "ACCOUNTANT", "INTERNAL_AUDITOR"] + MGMT, ["ACCOUNTANT", "CHIEF_ACCOUNTANT", "FINANCE_MANAGER"], ["FINANCE_MANAGER", "CHIEF_ACCOUNTANT"]),
    "reports":  (ALL, [], []),
}

for _mod, (_v, _e, _a) in MODULE_ACCESS.items():
    PERMISSIONS["p4.%s.view" % _mod] = list(_v)
    PERMISSIONS["p4.%s.edit" % _mod] = list(_e)
    PERMISSIONS["p4.%s.approve" % _mod] = list(_a)

# extend the legacy permission lists so new roles can sign in and export
PERMISSIONS["view"] = sorted(set(PERMISSIONS["view"]) | {"TREASURY_OFFICER", "TAX_SPECIALIST", "FINANCIAL_ANALYST"})
PERMISSIONS["export"] = sorted(set(PERMISSIONS["export"]) | {"TREASURY_OFFICER", "TAX_SPECIALIST", "FINANCIAL_ANALYST"})
PERMISSIONS["p3.view"] = PERMISSIONS["view"]
PERMISSIONS["group.view"] = PERMISSIONS["view"]
PERMISSIONS["p4.admin"] = ["SYSTEM_ADMIN"]

NEW_USERS = [
    ("treasury.officer", "Treasury Officer", "مسؤول الخزينة", "TREASURY_OFFICER"),
    ("tax.specialist", "Tax Specialist", "أخصائي ضرائب", "TAX_SPECIALIST"),
    ("financial.analyst", "Financial Analyst", "محلل مالي", "FINANCIAL_ANALYST"),
]


def ensure_users(session, password_hash):
    from sqlalchemy import select
    from .. import models as m
    for u, en, ar, role in NEW_USERS:
        if not session.execute(select(m.User).where(m.User.username == u)).scalars().first():
            session.add(m.User(username=u, full_name=en, full_name_ar=ar, role=role, password_hash=password_hash))
    session.flush()
