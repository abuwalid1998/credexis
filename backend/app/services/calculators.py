"""Deterministic credit calculations. These are the single source of truth for
numbers shown to users and passed to AI agents."""
from __future__ import annotations

from datetime import date
from typing import Any

from app.core.expressions import _to_date


def installment(principal: float, annual_rate_pct: float, months: int) -> float:
    if months <= 0 or principal <= 0:
        return 0.0
    r = (annual_rate_pct or 0) / 100 / 12
    if r == 0:
        return round(principal / months, 2)
    return round(principal * r / (1 - (1 + r) ** -months), 2)


def amortization_schedule(principal: float, annual_rate_pct: float, months: int,
                          start: date | None = None) -> list[dict[str, Any]]:
    from app.core.expressions import add_months

    pay = installment(principal, annual_rate_pct, months)
    r = (annual_rate_pct or 0) / 100 / 12
    balance = principal
    start = start or date.today()
    rows = []
    for n in range(1, months + 1):
        interest = round(balance * r, 2)
        principal_part = round(min(balance, pay - interest), 2)
        if n == months:
            principal_part = round(balance, 2)
        balance = round(balance - principal_part, 2)
        rows.append({"n": n, "due_date": add_months(start, n), "installment": round(principal_part + interest, 2),
                     "principal": principal_part, "interest": interest, "balance": max(balance, 0.0)})
    return rows


def age_on(dob: Any, on: date | None = None) -> float | None:
    d = _to_date(dob)
    if not d:
        return None
    on = on or date.today()
    return round((on - d).days / 365.25, 1)


def months_between(start: Any, end: date | None = None) -> int | None:
    d = _to_date(start)
    if not d:
        return None
    end = end or date.today()
    return max(0, (end.year - d.year) * 12 + end.month - d.month - (1 if end.day < d.day else 0))


def compute_metrics(data: dict[str, Any], product_config: dict[str, Any],
                    terms: dict[str, Any] | None = None) -> dict[str, Any]:
    """Compute affordability metrics. ``terms`` (amount/tenor/rate) override the requested loan,
    e.g. with the analyst's proposed or the approved terms."""
    customer = data.get("customer") or {}
    employment = data.get("employment") or {}
    fin = data.get("financials") or {}
    loan = data.get("loan") or {}
    pricing = (product_config or {}).get("pricing") or {}

    amount = float((terms or {}).get("amount") or loan.get("amount") or 0)
    tenor = int((terms or {}).get("tenor_months") or loan.get("tenor_months") or 0)
    rate = (terms or {}).get("interest_rate")
    if rate in (None, ""):
        rate = loan.get("interest_rate")
    if rate in (None, ""):
        rate = pricing.get("interest_rate", 0)
    rate = float(rate)

    monthly = installment(amount, rate, tenor)
    salary = float(employment.get("monthly_net_salary") or 0)
    other_income = float(fin.get("other_monthly_income") or 0)
    total_income = salary + other_income
    existing = float(fin.get("existing_monthly_obligations") or 0)
    card_limits = float(fin.get("credit_card_limits") or 0)
    card_obligation = round(card_limits * 0.05, 2)  # 5% of limits considered as monthly obligation
    total_obligations = round(existing + card_obligation + monthly, 2)
    dbr = round(total_obligations / total_income * 100, 2) if total_income else None

    collateral = data.get("collateral") or []
    collateral_value = round(sum(float(c.get("value") or 0) for c in collateral if isinstance(c, dict)), 2)
    ltv = round(amount / collateral_value * 100, 2) if collateral_value else None

    age = age_on(customer.get("date_of_birth"))
    admin_fee = max(amount * float(pricing.get("admin_fee_pct") or 0) / 100, float(pricing.get("admin_fee_min") or 0)) \
        if amount else 0
    total_repayment = round(monthly * tenor, 2)
    return {
        "amount": round(amount, 2),
        "tenor_months": tenor,
        "interest_rate": rate,
        "installment": monthly,
        "total_repayment": total_repayment,
        "total_interest": round(total_repayment - amount, 2),
        "admin_fee": round(admin_fee, 2),
        "net_disbursement": round(amount - admin_fee, 2),
        "monthly_income": round(total_income, 2),
        "existing_obligations": round(existing + card_obligation, 2),
        "total_obligations": total_obligations,
        "dbr": dbr,
        "disposable_income": round(total_income - total_obligations, 2),
        "collateral_value": collateral_value,
        "ltv": ltv,
        "age": age,
        "age_at_maturity": round(age + tenor / 12, 1) if age is not None else None,
        "employment_months": months_between(employment.get("employment_start_date")),
        "guarantor_count": len(data.get("guarantors") or []),
    }
