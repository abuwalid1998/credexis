"""Connectors to external bank systems.

Each connector has a ``mock`` mode (deterministic simulated data, for demos and
UAT) and an ``http`` mode that calls a bank-side adapter exposing the simple
REST contract documented in docs/INTEGRATIONS.md. Banks typically implement
that adapter on their ESB / API gateway in front of the core system.
"""
from __future__ import annotations

import hashlib
import random
from datetime import date
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.services.settings_service import get_integration


class IntegrationError(RuntimeError):
    pass


def _rng(seed: str) -> random.Random:
    return random.Random(int(hashlib.sha256((seed or "x").encode()).hexdigest()[:12], 16))


class _HttpConnector:
    def __init__(self, cfg: dict[str, Any], secrets: dict[str, str]):
        self.base_url = (cfg.get("base_url") or "").rstrip("/")
        self.timeout = float(cfg.get("timeout_seconds") or 20)
        self.headers = {}
        if secrets.get("api_key"):
            header = cfg.get("auth_header") or "Authorization"
            value = secrets["api_key"]
            self.headers[header] = f"Bearer {value}" if header.lower() == "authorization" else value

    def get(self, path: str, **params) -> dict[str, Any]:
        if not self.base_url:
            raise IntegrationError("Base URL not configured")
        try:
            r = httpx.get(f"{self.base_url}{path}", params=params, headers=self.headers, timeout=self.timeout)
            r.raise_for_status()
            return r.json()
        except httpx.HTTPError as exc:
            raise IntegrationError(str(exc)) from exc

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        if not self.base_url:
            raise IntegrationError("Base URL not configured")
        try:
            r = httpx.post(f"{self.base_url}{path}", json=body, headers=self.headers, timeout=self.timeout)
            r.raise_for_status()
            return r.json()
        except httpx.HTTPError as exc:
            raise IntegrationError(str(exc)) from exc


class CoreBankingClient:
    def __init__(self, db: Session):
        integ = get_integration(db, "core_banking")
        self.enabled = integ["enabled"]
        self.mode = integ["config"].get("mode", "mock")
        self.http = _HttpConnector(integ["config"], integ["secrets"]) if self.mode == "http" else None

    def customer_exposure(self, national_id: str | None, cif: str | None) -> dict[str, Any]:
        if not self.enabled:
            raise IntegrationError("Core banking integration is disabled")
        if self.http:
            return self.http.get("/customers/exposure", national_id=national_id, cif=cif)
        rng = _rng(f"cb:{national_id or cif}")
        loans = []
        for i in range(rng.choice([0, 0, 1, 1, 2])):
            limit = rng.choice([5000, 8000, 12000, 20000])
            loans.append({"account": f"LA{rng.randint(10**7, 10**8)}", "product": rng.choice(["Personal Loan", "Auto Loan"]),
                          "original_amount": limit, "outstanding": round(limit * rng.uniform(0.2, 0.9), 2),
                          "monthly_installment": round(limit / rng.choice([36, 48, 60]) * 1.1, 2),
                          "days_past_due": rng.choice([0, 0, 0, 0, 15])})
        return {
            "source": "core_banking:mock", "cif": cif or f"C{rng.randint(10**6, 10**7)}",
            "customer_since": date(rng.randint(2008, 2022), rng.randint(1, 12), 1).isoformat(),
            "segment": rng.choice(["Mass", "Mass", "Affluent"]),
            "salary_domiciled": rng.random() > 0.3,
            "average_balance_6m": round(rng.uniform(300, 9000), 2),
            "existing_loans": loans,
            "total_outstanding": round(sum(item["outstanding"] for item in loans), 2),
            "total_monthly_installments": round(sum(item["monthly_installment"] for item in loans), 2),
            "max_days_past_due_12m": max([item["days_past_due"] for item in loans] or [0]),
        }

    def book_loan(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.http:
            return self.http.post("/loans", payload)
        rng = _rng(f"book:{payload.get('reference')}")
        return {"source": "core_banking:mock", "loan_account_number": f"LN{rng.randint(10**9, 10**10)}",
                "status": "BOOKED"}

    def loan_status(self, loans: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Repayment status of booked loans. ``loans`` items carry loan_account_number (and, for the
        simulator, amount, installment, tenor_months and disbursement_date)."""
        if not self.enabled:
            raise IntegrationError("Core banking integration is disabled")
        if self.http:
            res = self.http.post("/loans/status", {"accounts": [item["loan_account_number"] for item in loans]})
            return res.get("loans") or []
        today = date.today()
        out = []
        for item in loans:
            acct = item["loan_account_number"]
            rng = _rng(f"perf:{acct}")
            dpd = rng.choices([0, rng.randint(1, 30), rng.randint(31, 60), rng.randint(61, 90), rng.randint(91, 240)],
                              weights=[62, 16, 9, 5, 8])[0]
            installment = float(item.get("installment") or 0)
            amount, tenor = float(item.get("amount") or 0), int(item.get("tenor_months") or 1)
            try:
                start = date.fromisoformat(str(item.get("disbursement_date"))[:10])
            except ValueError:
                start = today
            dpd = min(dpd, max(0, (today - start).days - 30))  # the first installment falls due after a month
            paid = max(0, min(tenor, (today.year - start.year) * 12 + today.month - start.month - (dpd + 29) // 30))
            outstanding = round(max(0.0, amount * (1 - paid / tenor)), 2)
            overdue_n = (dpd + 29) // 30
            out.append({"loan_account_number": acct, "status": "PAST_DUE" if dpd else "CURRENT",
                        "days_past_due": dpd, "outstanding_balance": outstanding,
                        "overdue_amount": round(installment * overdue_n, 2), "installments_overdue": overdue_n,
                        "last_payment_date": None if dpd > 60 else (today.replace(day=1)).isoformat(),
                        "next_due_date": today.replace(day=min(28, start.day)).isoformat(),
                        "as_of": today.isoformat()})
        return out

    def test(self) -> str:
        if self.http:
            self.http.get("/health")
            return "Core banking adapter reachable"
        return "Mock mode active (simulated responses)"


class CreditBureauClient:
    def __init__(self, db: Session):
        integ = get_integration(db, "credit_bureau")
        self.enabled = integ["enabled"]
        self.mode = integ["config"].get("mode", "mock")
        self.http = _HttpConnector(integ["config"], integ["secrets"]) if self.mode == "http" else None

    def report(self, national_id: str | None, full_name: str | None = None) -> dict[str, Any]:
        if not self.enabled:
            raise IntegrationError("Credit bureau integration is disabled")
        if not national_id:
            raise IntegrationError("National ID is required for a bureau inquiry")
        if self.http:
            return self.http.get("/reports", national_id=national_id)
        rng = _rng(f"cb2:{national_id}")
        score = rng.randint(520, 820)
        return {
            "source": "credit_bureau:mock", "national_id": national_id, "score": score,
            "grade": "A" if score >= 740 else "B" if score >= 670 else "C" if score >= 600 else "D",
            "active_facilities": rng.randint(0, 3),
            "external_monthly_obligations": rng.choice([0, 0, 120, 250, 400]),
            "delinquencies_24m": rng.choice([0, 0, 0, 1, 2]) if score < 680 else 0,
            "bounced_cheques_12m": rng.choice([0, 0, 0, 1]) if score < 620 else 0,
            "inquiries_6m": rng.randint(0, 4),
            "report_date": date.today().isoformat(),
        }

    def test(self) -> str:
        if self.http:
            self.http.get("/health")
            return "Credit bureau adapter reachable"
        return "Mock mode active (simulated responses)"
