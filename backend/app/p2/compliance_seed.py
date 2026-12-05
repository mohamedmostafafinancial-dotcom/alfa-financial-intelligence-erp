from datetime import date

from . import models as p
from .compliance import WHT_RATES, generate_einvoices


def seed_compliance(s):
    rows = [(date(2026, 1, 20), "Gulf Tech Consulting FZE (fictional)", "Technical services", 180_000),
            (date(2026, 2, 25), "Europa Licensing GmbH (fictional)", "Royalties", 95_000),
            (date(2026, 3, 18), "Nile Management Services (fictional)", "Management fees", 120_000),
            (date(2026, 4, 12), "Dubai Finance Ltd (fictional)", "Interest", 410_000),
            (date(2026, 5, 9), "London Advisory LLP (fictional)", "Other services", 76_000)]
    for d, payee, typ, gross in rows:
        rate = WHT_RATES[typ]
        withheld = round(gross * rate / 100, 2) + (250 if typ == "Other services" else 0)   # one under/over-withholding to reconcile
        s.add(p.WhtRecord(date=d, payee=payee, payment_type=typ, gross=gross, rate_pct=rate, withheld=withheld))
    s.flush()
    generate_einvoices(s, 25)
