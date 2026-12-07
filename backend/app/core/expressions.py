"""Safe expression language used by product rules, contract field mappings,
contract selection rules and QC auto-checks.

Syntax is a strict subset of Python expressions:

    loan.amount <= 50000 and metrics.dbr <= product.limits.max_dbr
    fmt_money(approved.amount) + " " + approved.currency
    "VEHICLE" in pluck(collateral, "type")

Only literals, names from the evaluation context, attribute/index access,
arithmetic, comparisons, boolean logic, conditional expressions and a
whitelist of helper functions are allowed. Missing attributes resolve to
``None`` instead of raising, so rules stay robust to partially-filled data.
"""
from __future__ import annotations

import ast
import math
import operator
from datetime import date, datetime, timedelta
from typing import Any


class ExpressionError(ValueError):
    pass


# ---------------------------------------------------------------- helpers ---

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
         "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_SCALES = [(10**12, "trillion"), (10**9, "billion"), (10**6, "million"), (1000, "thousand"), (100, "hundred")]


def _int_words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("-" + _ONES[n % 10] if n % 10 else "")
    for value, name in _SCALES:
        if n >= value:
            head, rest = divmod(n, value)
            words = f"{_int_words(head)} {name}"
            if rest:
                words += (" and " if rest < 100 else " ") + _int_words(rest)
            return words
    return str(n)


def number_to_words(value: Any, currency: str = "", minor: str = "cents") -> str:
    if value in (None, ""):
        return ""
    value = round(float(value), 2)
    whole = int(value)
    cents = int(round((value - whole) * 100))
    text = _int_words(whole)
    if currency:
        text += f" {currency}"
    if cents:
        text += f" and {_int_words(cents)} {minor}"
    return text[:1].upper() + text[1:]


def fmt_money(value: Any, decimals: int = 2) -> str:
    if value in (None, ""):
        return ""
    return f"{float(value):,.{decimals}f}"


def fmt_pct(value: Any, decimals: int = 2) -> str:
    if value in (None, ""):
        return ""
    return f"{float(value):.{decimals}f}%"


def _to_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.fromisoformat(str(value)[:19]).date() if "T" in str(value) else date.fromisoformat(str(value)[:10])


def fmt_date(value: Any, fmt: str = "%d/%m/%Y") -> str:
    d = _to_date(value)
    return d.strftime(fmt) if d else ""


def add_months(value: Any, months: int) -> str:
    d = _to_date(value) or date.today()
    month = d.month - 1 + int(months)
    year = d.year + month // 12
    month = month % 12 + 1
    days = [31, 29 if year % 4 == 0 and (year % 100 or year % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    return date(year, month, min(d.day, days[month - 1])).isoformat()


def add_days(value: Any, days: int) -> str:
    d = _to_date(value) or date.today()
    return (d + timedelta(days=int(days))).isoformat()


def years_between(a: Any, b: Any = None) -> float | None:
    da, db = _to_date(a), _to_date(b) or date.today()
    if not da:
        return None
    return round((db - da).days / 365.25, 2)


def pluck(items: Any, key: str) -> list:
    return [(i or {}).get(key) for i in (items or []) if isinstance(i, dict)]


def join(items: Any, sep: str = ", ") -> str:
    return sep.join(str(i) for i in (items or []) if i not in (None, ""))


def default(value: Any, fallback: Any) -> Any:
    return fallback if value in (None, "", []) else value


def safe_sum(items: Any) -> float:
    return float(sum(float(i or 0) for i in (items or [])))


def numbered(items: Any) -> str:
    return "\n".join(f"{i}. {t}" for i, t in enumerate([x for x in (items or []) if x], 1))


FUNCTIONS: dict[str, Any] = {
    "abs": abs, "round": round, "min": min, "max": max, "len": lambda x: len(x or []), "sum": safe_sum,
    "str": lambda x="": "" if x is None else str(x), "int": lambda x=0: int(float(x or 0)),
    "float": lambda x=0: float(x or 0), "bool": bool, "upper": lambda s: str(s or "").upper(),
    "lower": lambda s: str(s or "").lower(), "title": lambda s: str(s or "").title(),
    "ceil": math.ceil, "floor": math.floor, "any": any, "all": all,
    "fmt_money": fmt_money, "fmt_pct": fmt_pct, "fmt_date": fmt_date, "number_to_words": number_to_words,
    "add_months": add_months, "add_days": add_days, "years_between": years_between, "pluck": pluck,
    "join": join, "default": default, "numbered": numbered, "today": lambda: date.today().isoformat(),
    "contains": lambda haystack, needle: needle in (haystack or []),
    "concat": lambda *parts: "".join("" if p is None else str(p) for p in parts),
}

_BIN_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
            ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_CMP_OPS = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
            ast.Gt: operator.gt, ast.GtE: operator.ge, ast.In: lambda a, b: a in (b or []),
            ast.NotIn: lambda a, b: a not in (b or []), ast.Is: operator.is_, ast.IsNot: operator.is_not}

MAX_LENGTH = 2000


class _Evaluator:
    def __init__(self, context: dict[str, Any]):
        self.context = context

    def eval(self, node: ast.AST) -> Any:  # noqa: C901 - a dispatcher
        match node:
            case ast.Expression(body=body):
                return self.eval(body)
            case ast.Constant(value=value):
                return value
            case ast.Name(id=name):
                if name in self.context:
                    return self.context[name]
                if name in ("true", "false", "null"):
                    return {"true": True, "false": False, "null": None}[name]
                if name in FUNCTIONS:
                    return FUNCTIONS[name]
                return None
            case ast.Attribute(value=value, attr=attr):
                if attr.startswith("_"):
                    raise ExpressionError("Access to private attributes is not allowed")
                base = self.eval(value)
                return base.get(attr) if isinstance(base, dict) else None
            case ast.Subscript(value=value, slice=sl):
                base, key = self.eval(value), self.eval(sl)
                try:
                    return base[key] if base is not None else None
                except (KeyError, IndexError, TypeError):
                    return None
            case ast.BoolOp(op=op, values=values):
                if isinstance(op, ast.And):
                    result: Any = True
                    for v in values:
                        result = self.eval(v)
                        if not result:
                            return result
                    return result
                result = False
                for v in values:
                    result = self.eval(v)
                    if result:
                        return result
                return result
            case ast.UnaryOp(op=op, operand=operand):
                val = self.eval(operand)
                if isinstance(op, ast.Not):
                    return not val
                if isinstance(op, ast.USub):
                    return -(val or 0)
                if isinstance(op, ast.UAdd):
                    return +(val or 0)
            case ast.BinOp(left=left, op=op, right=right):
                fn = _BIN_OPS.get(type(op))
                if not fn:
                    raise ExpressionError("Unsupported operator")
                lv, rv = self.eval(left), self.eval(right)
                if lv is None or rv is None:
                    return None
                if isinstance(op, ast.Pow) and abs(rv) > 100:
                    raise ExpressionError("Exponent too large")
                try:
                    return fn(lv, rv)
                except ZeroDivisionError:
                    return None
                except TypeError as exc:
                    raise ExpressionError(str(exc)) from exc
            case ast.Compare(left=left, ops=ops, comparators=comps):
                lv = self.eval(left)
                for op, comp in zip(ops, comps):
                    rv = self.eval(comp)
                    fn = _CMP_OPS[type(op)]
                    if lv is None and type(op) in (ast.Lt, ast.LtE, ast.Gt, ast.GtE):
                        return False
                    if rv is None and type(op) in (ast.Lt, ast.LtE, ast.Gt, ast.GtE):
                        return False
                    try:
                        if not fn(lv, rv):
                            return False
                    except TypeError:
                        return False
                    lv = rv
                return True
            case ast.IfExp(test=test, body=body, orelse=orelse):
                return self.eval(body) if self.eval(test) else self.eval(orelse)
            case ast.Call(func=ast.Name(id=fname), args=args, keywords=kws):
                fn = FUNCTIONS.get(fname)
                if fn is None:
                    raise ExpressionError(f"Unknown function '{fname}'")
                try:
                    return fn(*[self.eval(a) for a in args], **{k.arg: self.eval(k.value) for k in kws if k.arg})
                except ExpressionError:
                    raise
                except Exception as exc:  # noqa: BLE001 - surface helper errors uniformly
                    raise ExpressionError(f"{fname}(): {exc}") from exc
            case ast.List(elts=elts) | ast.Tuple(elts=elts):
                return [self.eval(e) for e in elts]
            case ast.Dict(keys=keys, values=values):
                return {self.eval(k): self.eval(v) for k, v in zip(keys, values) if k is not None}
            case ast.JoinedStr(values=values):
                return "".join(str(self.eval(v.value) if isinstance(v, ast.FormattedValue) else v.value)
                               for v in values)
        raise ExpressionError(f"Unsupported syntax: {type(node).__name__}")


def compile_expression(expression: str) -> ast.Expression:
    if not isinstance(expression, str) or not expression.strip():
        raise ExpressionError("Expression is empty")
    if len(expression) > MAX_LENGTH:
        raise ExpressionError("Expression is too long")
    try:
        return ast.parse(expression.strip(), mode="eval")
    except SyntaxError as exc:
        raise ExpressionError(f"Syntax error: {exc.msg}") from exc


def evaluate(expression: str, context: dict[str, Any]) -> Any:
    return _Evaluator(context).eval(compile_expression(expression))


def validate(expression: str, context: dict[str, Any] | None = None) -> str | None:
    """Returns an error message or None when the expression is valid."""
    try:
        evaluate(expression, context or {})
        return None
    except ExpressionError as exc:
        return str(exc)


def flatten_paths(obj: Any, prefix: str = "", depth: int = 0) -> list[dict[str, Any]]:
    """List of {path, sample} for UI variable pickers."""
    out: list[dict[str, Any]] = []
    if depth > 4:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            path = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict):
                out.extend(flatten_paths(v, path, depth + 1))
            elif isinstance(v, list):
                out.append({"path": path, "sample": f"[{len(v)} items]"})
                if v and isinstance(v[0], dict):
                    out.extend(flatten_paths(v[0], f"{path}[0]", depth + 1))
            else:
                out.append({"path": path, "sample": v})
    return out
