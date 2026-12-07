"""Evaluation context + product policy rule engine."""
from __future__ import annotations

from datetime import date
from typing import Any

from app.core.expressions import ExpressionError, add_months, evaluate
from app.services.calculators import compute_metrics


def current_terms(app) -> dict[str, Any] | None:
    """Approved terms if approved, else analyst-proposed terms, else None (= requested)."""
    if app.approval and app.approval.get("terms"):
        return app.approval["terms"]
    if app.analyst_review and app.analyst_review.get("proposed_terms"):
        return app.analyst_review["proposed_terms"]
    return None


def build_context(app, institution: dict[str, Any] | None = None, terms: dict[str, Any] | None = None) -> dict[str, Any]:
    data = app.data or {}
    snapshot = app.product_snapshot or {}
    cfg = snapshot.get("config") or {}
    terms = terms or current_terms(app)
    metrics = compute_metrics(data, cfg, terms)
    approval = app.approval or {}
    start = date.today()
    approved = None
    if approval.get("terms"):
        approved = {
            **approval["terms"],
            "installment": metrics["installment"],
            "total_repayment": metrics["total_repayment"],
            "total_interest": metrics["total_interest"],
            "admin_fee": metrics["admin_fee"],
            "net_disbursement": metrics["net_disbursement"],
            "currency": app.currency,
            "first_installment_date": add_months(start, 1),
            "maturity_date": add_months(start, int(approval["terms"].get("tenor_months") or app.tenor_months)),
            "approved_by": approval.get("approved_by_name"),
            "approved_at": approval.get("approved_at"),
        }
    collateral = data.get("collateral") or []
    guarantors = data.get("guarantors") or []
    return {
        "application": {
            "reference": app.reference, "status": app.status, "branch": app.branch, "channel": app.channel,
            "date": (app.submitted_at or app.created_at).date().isoformat() if (app.submitted_at or app.created_at) else start.isoformat(),
            "officer_name": app.created_by.full_name if getattr(app, "created_by", None) else None,
        },
        "customer": data.get("customer") or {},
        "employment": data.get("employment") or {},
        "financials": data.get("financials") or {},
        "loan": {**(data.get("loan") or {}), "currency": app.currency},
        "collateral": collateral,
        "primary_collateral": collateral[0] if collateral else {},
        "guarantors": guarantors,
        "guarantor": guarantors[0] if guarantors else {},
        "extra": data.get("extra") or {},
        "bureau": data.get("bureau") or {},
        "exposure": data.get("exposure") or {},
        "metrics": metrics,
        "product": {"code": snapshot.get("code", app.product_code), "name": snapshot.get("name"),
                    "category": snapshot.get("category"), "currency": snapshot.get("currency"),
                    "limits": cfg.get("limits") or {}, "pricing": cfg.get("pricing") or {}},
        "approved": approved or {},
        "conditions": approval.get("conditions") or [],
        "special_conditions": approval.get("special_conditions_text") or "",
        "bank": institution or {},
        "today": start.isoformat(),
    }


def _n(v):
    """Human-friendly number for rule messages: 75000.0 -> 75,000; 7.5 -> 7.5."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return v
    return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.2f}".rstrip("0").rstrip(".")


def _res(code, description, passed, severity="HARD", actual=None, limit=None, message=None, policy_ref=None,
         source="LIMIT", status=None) -> dict[str, Any]:
    return {
        "code": code, "description": description, "severity": severity, "source": source,
        "status": status or ("PASS" if passed else "FAIL"), "actual": actual, "limit": limit,
        "message": message, "policy_ref": policy_ref,
    }


def evaluate_rules(ctx: dict[str, Any], product_config: dict[str, Any]) -> list[dict[str, Any]]:
    cfg = product_config or {}
    lim = cfg.get("limits") or {}
    pricing = cfg.get("pricing") or {}
    m = ctx["metrics"]
    results: list[dict[str, Any]] = []

    amt, tenor = m["amount"], m["tenor_months"]
    results.append(_res("LIMIT_AMOUNT", "Loan amount within product range",
                        lim.get("min_amount", 0) <= amt <= lim.get("max_amount", float("inf")), actual=amt,
                        limit=f"{_n(lim.get('min_amount'))} - {_n(lim.get('max_amount'))}"))
    results.append(_res("LIMIT_TENOR", "Tenor within product range (months)",
                        lim.get("min_tenor_months", 0) <= tenor <= lim.get("max_tenor_months", 10**6), actual=tenor,
                        limit=f"{_n(lim.get('min_tenor_months'))} - {_n(lim.get('max_tenor_months'))}"))
    age, age_mat = m.get("age"), m.get("age_at_maturity")
    if age is None:
        results.append(_res("LIMIT_MIN_AGE", "Applicant minimum age", False, status="INSUFFICIENT_DATA",
                            message="Date of birth missing"))
    else:
        results.append(_res("LIMIT_MIN_AGE", "Applicant minimum age", age >= lim.get("min_age", 18),
                            actual=age, limit=f">= {_n(lim.get('min_age', 18))}"))
        results.append(_res("LIMIT_AGE_AT_MATURITY", "Age at loan maturity",
                            age_mat <= lim.get("max_age_at_maturity", 200), actual=age_mat,
                            limit=f"<= {_n(lim.get('max_age_at_maturity'))}"))
    if m.get("dbr") is None:
        results.append(_res("LIMIT_DBR", "Debt burden ratio", False, status="INSUFFICIENT_DATA",
                            message="Monthly income missing"))
    else:
        results.append(_res("LIMIT_DBR", "Debt burden ratio (total obligations / net income)",
                            m["dbr"] <= lim.get("max_dbr", 100), actual=m["dbr"], limit=f"<= {_n(lim.get('max_dbr'))}%"))
    if lim.get("max_ltv"):
        ltv = m.get("ltv")
        results.append(_res("LIMIT_LTV", "Loan-to-value ratio", ltv is not None and ltv <= lim["max_ltv"],
                            actual=ltv, limit=f"<= {_n(lim['max_ltv'])}%",
                            message=None if ltv is not None else "No collateral value provided"))
    if lim.get("min_monthly_income"):
        results.append(_res("LIMIT_MIN_INCOME", "Minimum monthly net income",
                            m["monthly_income"] >= lim["min_monthly_income"], actual=m["monthly_income"],
                            limit=f">= {_n(lim['min_monthly_income'])}"))
    if lim.get("min_employment_months"):
        emp = m.get("employment_months")
        results.append(_res("LIMIT_EMPLOYMENT", "Minimum length of service (months)",
                            emp is not None and emp >= lim["min_employment_months"], actual=emp,
                            limit=f">= {_n(lim['min_employment_months'])}"))
    eligible = cfg.get("eligible_employment_types") or []
    emp_type = (ctx.get("employment") or {}).get("employment_type")
    if eligible:
        results.append(_res("EMPLOYMENT_TYPE", "Eligible employment type", emp_type in eligible, actual=emp_type,
                            limit=", ".join(eligible)))
    rate = m.get("interest_rate")
    if pricing:
        results.append(_res("PRICING_RATE", "Interest rate within product pricing band",
                            pricing.get("min_rate", 0) <= rate <= pricing.get("max_rate", 100), severity="SOFT",
                            actual=rate, limit=f"{_n(pricing.get('min_rate'))}% - {_n(pricing.get('max_rate'))}%"))
    col = cfg.get("collateral") or {}
    if col.get("required"):
        types = [c.get("type") for c in ctx.get("collateral") or []]
        ok = bool(types) and (not col.get("allowed_types") or any(t in col["allowed_types"] for t in types))
        results.append(_res("COLLATERAL_REQUIRED", "Acceptable collateral provided", ok, actual=", ".join(filter(None, types)) or None,
                            limit=", ".join(col.get("allowed_types") or []) or "Any"))
    gua = cfg.get("guarantor") or {}
    if gua.get("required_when"):
        try:
            needed = bool(evaluate(gua["required_when"], ctx))
        except ExpressionError:
            needed = False
        if needed:
            count = len(ctx.get("guarantors") or [])
            results.append(_res("GUARANTOR_REQUIRED", "Guarantor(s) required", count >= gua.get("min_count", 1),
                                actual=count, limit=f">= {_n(gua.get('min_count', 1))} (when {_n(gua['required_when'])})"))

    for rule in cfg.get("rules") or []:
        try:
            if rule.get("applies_when") and not evaluate(rule["applies_when"], ctx):
                results.append(_res(rule["code"], rule["description"], True, severity=rule.get("severity", "HARD"),
                                    source="RULE", status="NOT_APPLICABLE", policy_ref=rule.get("policy_ref")))
                continue
            passed = bool(evaluate(rule["expression"], ctx))
            results.append(_res(rule["code"], rule["description"], passed, severity=rule.get("severity", "HARD"),
                                source="RULE", limit=rule["expression"], policy_ref=rule.get("policy_ref"),
                                message=None if passed else rule.get("message")))
        except ExpressionError as exc:
            results.append(_res(rule["code"], rule["description"], False, severity=rule.get("severity", "HARD"),
                                source="RULE", status="ERROR", message=str(exc), policy_ref=rule.get("policy_ref")))
    return results


def document_checklist(ctx: dict[str, Any], product_config: dict[str, Any], uploaded_types: set[str],
                       stage: str | None = None) -> list[dict[str, Any]]:
    out = []
    for doc in (product_config or {}).get("documents") or []:
        if stage and doc.get("stage", "APPLICATION") != stage:
            continue
        required = doc.get("mandatory", True)
        if doc.get("condition"):
            try:
                required = required and bool(evaluate(doc["condition"], ctx))
                applicable = bool(evaluate(doc["condition"], ctx))
            except ExpressionError:
                applicable = True
            if not applicable:
                continue
        out.append({"code": doc["code"], "name": doc["name"], "mandatory": required, "stage": doc.get("stage"),
                    "provided": doc["code"] in uploaded_types})
    return out


def summarize_rules(results: list[dict[str, Any]]) -> dict[str, int]:
    summary = {"PASS": 0, "FAIL": 0, "HARD_FAIL": 0, "SOFT_FAIL": 0, "OTHER": 0}
    for r in results:
        if r["status"] == "PASS":
            summary["PASS"] += 1
        elif r["status"] == "FAIL":
            summary["FAIL"] += 1
            summary["HARD_FAIL" if r["severity"] == "HARD" else "SOFT_FAIL"] += 1
        else:
            summary["OTHER"] += 1
    return summary
