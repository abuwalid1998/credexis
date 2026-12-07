"""Sample application data used for variable catalogs, template previews and demo seeding."""
from __future__ import annotations

from datetime import date, datetime, timezone
from types import SimpleNamespace
from typing import Any

SAMPLE_DATA: dict[str, Any] = {
    "customer": {
        "full_name": "Sara Ahmad Khalil", "national_id": "401234567", "date_of_birth": "1988-04-12",
        "gender": "FEMALE", "marital_status": "MARRIED", "nationality": "National", "dependents": 2,
        "mobile": "+000 599 000 111", "email": "sara.khalil@example.com", "address": "12 Olive Street",
        "city": "Capital City", "id_expiry_date": "2031-05-01",
    },
    "employment": {
        "employment_type": "PUBLIC_SECTOR", "employer_name": "Ministry of Education", "job_title": "Senior Teacher",
        "employment_start_date": "2012-09-01", "monthly_net_salary": 1850, "salary_transfer": True,
    },
    "financials": {"other_monthly_income": 0, "existing_monthly_obligations": 210, "credit_card_limits": 1000,
                   "monthly_expenses": 600},
    "loan": {"amount": 15000, "tenor_months": 48, "purpose": "Home renovation", "interest_rate": 7.5,
             "disbursement_account": "0012-345678-001"},
    "collateral": [],
    "guarantors": [],
    "extra": {},
}


def sample_application(product: Any | None = None) -> SimpleNamespace:
    now = datetime.now(timezone.utc)
    snap = {"code": getattr(product, "code", "PL-STD"), "name": getattr(product, "name", "Personal Loan"),
            "category": getattr(product, "category", "PERSONAL"), "currency": getattr(product, "currency", "USD"),
            "config": getattr(product, "config", {}) or {}}
    return SimpleNamespace(
        id=0, reference="LN-2026-000123", status="CONTRACT_PREPARATION", branch="Main Branch", channel="BRANCH",
        product_code=snap["code"], product_snapshot=snap, currency=snap["currency"], tenor_months=48,
        requested_amount=15000, data=SAMPLE_DATA, created_at=now, submitted_at=now,
        created_by=SimpleNamespace(full_name="Relationship Manager"), analyst_review=None,
        approval={"terms": {"amount": 15000, "tenor_months": 48, "interest_rate": 7.5},
                  "conditions": ["Salary assignment letter from the employer obtained",
                                 "Life insurance policy assigned to the bank"],
                  "special_conditions_text": "1. The Borrower shall assign the monthly salary to the Bank.\n"
                                             "2. The Borrower shall maintain life insurance assigned to the Bank.",
                  "approved_by_name": "Chief Credit Officer", "approved_at": date.today().isoformat()},
    )
