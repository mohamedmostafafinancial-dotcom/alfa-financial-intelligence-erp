"""Declarative module registry. Each business module exposes resources (list/create/actions), calculators
(pure engines), a dashboard and exports. The API (api.py) and the frontend render forms from these specs, so every
button maps to a handler that writes to or reads from the database."""
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Callable, List, Optional


class ValidationError(Exception):
    pass


@dataclass
class F:
    name: str
    type: str = "text"            # text number date select textarea bool
    en: str = ""
    ar: str = ""
    required: bool = True
    options: Optional[list] = None
    min: Optional[float] = None
    default: object = None

    def spec(self):
        return dict(name=self.name, type=self.type, en=self.en or self.name, ar=self.ar or self.en or self.name,
                    required=self.required, options=self.options, min=self.min, default=self.default)


def coerce(fields: List[F], payload: dict) -> dict:
    out = {}
    for f in fields:
        v = payload.get(f.name)
        if v in (None, ""):
            if f.required and f.default is None:
                raise ValidationError("%s is required" % f.name)
            out[f.name] = f.default
            continue
        try:
            if f.type == "number":
                v = Decimal(str(v))
                if f.min is not None and v < Decimal(str(f.min)):
                    raise ValidationError("%s must be at least %s" % (f.name, f.min))
            elif f.type == "date":
                v = v if isinstance(v, date) else date.fromisoformat(str(v)[:10])
            elif f.type == "bool":
                v = v in (True, "true", "1", 1, "on")
            elif f.type == "select":
                if f.options and str(v) not in [str(o) for o in f.options]:
                    raise ValidationError("%s must be one of %s" % (f.name, ", ".join(map(str, f.options))))
                v = str(v)
            else:
                v = str(v).strip()
                if len(v) > 400:
                    raise ValidationError("%s is too long" % f.name)
        except (InvalidOperation, ValueError):
            raise ValidationError("%s has an invalid value" % f.name)
        out[f.name] = v
    return out


@dataclass
class Action:
    key: str
    en: str
    ar: str
    level: str                    # "edit" or "approve" (maps to p4.<module>.<level>)
    fn: Callable                  # fn(session, user, row_id, payload) -> dict
    fields: List[F] = field(default_factory=list)


@dataclass
class Resource:
    key: str
    en: str
    ar: str
    fields: List[F]
    list_fn: Callable             # (session, q, filters) -> list[dict]
    create_fn: Optional[Callable] = None     # (session, user, data) -> dict
    actions: List[Action] = field(default_factory=list)
    filters: List[str] = field(default_factory=list)

    def spec(self):
        return dict(key=self.key, en=self.en, ar=self.ar, fields=[f.spec() for f in self.fields],
                    creatable=self.create_fn is not None, filters=self.filters,
                    actions=[dict(key=a.key, en=a.en, ar=a.ar, level=a.level, fields=[f.spec() for f in a.fields])
                             for a in self.actions])


@dataclass
class Calc:
    key: str
    en: str
    ar: str
    fields: List[F]
    fn: Callable                  # (session, data) -> dict
    method_en: str = ""
    method_ar: str = ""
    level: str = "view"

    def spec(self):
        return dict(key=self.key, en=self.en, ar=self.ar, fields=[f.spec() for f in self.fields],
                    method_en=self.method_en, method_ar=self.method_ar, level=self.level)


@dataclass
class Module:
    key: str
    en: str
    ar: str
    resources: List[Resource]
    calcs: List[Calc]
    dashboard: Callable           # (session) -> dict(cards=[...], tables=[...])
    exports: List[tuple] = field(default_factory=list)   # (key, en, ar, fn(session)->(headers, rows))
    status: str = "functional"

    def spec(self):
        return dict(key=self.key, en=self.en, ar=self.ar, status=self.status,
                    resources=[r.spec() for r in self.resources], calcs=[c.spec() for c in self.calcs],
                    exports=[dict(key=k, en=e, ar=a) for k, e, a, _ in self.exports])


MODULES: dict = {}


def register(mod: Module):
    MODULES[mod.key] = mod
    return mod


def jsonable(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [jsonable(x) for x in v]
    return v


def row(obj, cols):
    return {c: jsonable(getattr(obj, c)) for c in cols}


def like_filter(rows, q, keys):
    if not q:
        return rows
    ql = q.lower()
    return [r for r in rows if any(ql in str(r.get(k, "")).lower() for k in keys)]
