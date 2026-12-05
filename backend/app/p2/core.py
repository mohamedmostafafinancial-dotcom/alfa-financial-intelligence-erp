"""Shared helpers for the Phase 2 engines: account lookup, money rounding, report shape."""
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m

D = Decimal
ZERO = D("0.00")
PL_TYPES = m.PL_TYPES

# Accounts that exist only in the group ledger (not in the Phase 1 chart): code -> (en, ar, type, subtype)
P2_ACCOUNTS = {
    "1290": ("Intercompany Receivable", "ذمم مدينة بين شركات المجموعة", "ASSET", "intercompany"),
    "2190": ("Intercompany Payable", "ذمم دائنة بين شركات المجموعة", "LIABILITY", "intercompany"),
    "4990": ("Intercompany Revenue", "إيرادات بين شركات المجموعة", "REVENUE", "intercompany"),
    "6990": ("Intercompany Expense", "مصروفات بين شركات المجموعة", "OPEX", "intercompany"),
    "1710": ("Investment in Subsidiaries", "استثمارات في شركات تابعة", "ASSET", "investment"),
    "3190": ("Non-controlling Interests", "حقوق الأقلية", "EQUITY", "nci"),
    "3191": ("Foreign Currency Translation Reserve (OCI)", "احتياطي فروق ترجمة العملات", "EQUITY", "cta"),
    "7191": ("Unrealized FX Gain", "أرباح فروقات عملة غير محققة", "OTHER_INCOME", "fx"),
    "8191": ("Unrealized FX Loss", "خسائر فروقات عملة غير محققة", "FINANCE_COST", "fx"),
    "9990": ("Intercompany Elimination Difference", "فروقات استبعاد بين الشركات", "LIABILITY", "intercompany"),
    "1721": ("Deferred Tax Asset", "أصل ضريبي مؤجل", "ASSET", "deferred_tax"),
    "2391": ("Deferred Tax Liability", "التزام ضريبي مؤجل", "LIABILITY", "deferred_tax"),
    "1491": ("Contract Asset (IFRS 15)", "أصل عقد", "ASSET", "contract_asset"),
    "2191": ("Contract Liability (IFRS 15)", "التزام عقد", "LIABILITY", "contract_liability"),
    "2192": ("Provision (IAS 37)", "مخصصات (معيار 37)", "LIABILITY", "provision"),
    "6191": ("Provision Expense", "مصروف مخصصات", "OPEX", "provision"),
    "6192": ("Impairment Loss (IAS 36)", "خسارة تدني (معيار 36)", "OPEX", "impairment"),
    "6193": ("Expected Credit Loss Expense", "مصروف خسائر ائتمانية متوقعة", "OPEX", "ecl"),
    "5191": ("Inventory Write-down to NRV", "تخفيض المخزون لصافي القيمة", "COST_OF_REVENUE", "inventory"),
    "7192": ("Interest Income (Amortised Cost)", "إيراد فوائد بالتكلفة المطفأة", "OTHER_INCOME", "finance"),
    "6194": ("Income Tax Expense", "مصروف ضريبة الدخل", "ZAKAT_TAX", "tax"),
    "6195": ("Deferred Tax Expense", "مصروف ضريبة مؤجلة", "ZAKAT_TAX", "tax"),
}


def q2(x) -> Decimal:
    return D(str(x)).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def acct_info(session: Session, code: str):
    """(name_en, name_ar, type, subtype) from the Phase 1 chart or the Phase 2 extras."""
    if code in P2_ACCOUNTS:
        return P2_ACCOUNTS[code]
    a = session.execute(select(m.Account).where(m.Account.code == code)).scalars().first()
    if not a:
        raise ValueError(f"Unknown account {code}")
    return (a.name_en, a.name_ar, a.type, a.subtype)


def cols(*spec):
    return [dict(key=k, en=en, ar=ar, fmt=f) for k, en, ar, f in spec]


def report(key, group, en, ar, columns, rows, meta=None):
    return dict(key=key, group=group, title_en=en, title_ar=ar, columns=columns, rows=rows, meta=meta or {})
