"""Credit policy exceptions.

The assigned credit analyst requests an exception for each policy rule the
recommended terms breach (or for any other deviation: pricing, documentation).
The exception authority - the Chief Credit Officer by default, configurable in
Settings > Workflow - approves or rejects each request. A facility whose terms
breach a hard limit cannot be approved until every breached rule is covered by
an approved exception.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.core.security import Role
from app.models import CreditException, LoanApplication, User
from app.services.settings_service import get_setting

CATEGORIES = ("POLICY", "PRICING", "DOCUMENTATION", "OTHER")
OPEN = ("PENDING", "APPROVED")


class ExceptionError(ValueError):
    pass


def authority_role(db: Session) -> str:
    return get_setting(db, "workflow").get("exception_approver_role") or Role.CHIEF_CREDIT_OFFICER.value


def exception_out(e: CreditException) -> dict[str, Any]:
    return {"id": e.id, "application_id": e.application_id, "rule_code": e.rule_code, "category": e.category,
            "severity": e.severity, "title": e.title, "policy_requirement": e.policy_requirement,
            "actual_value": e.actual_value, "justification": e.justification, "mitigants": e.mitigants,
            "supporting_email_ids": e.supporting_email_ids or [], "status": e.status,
            "requested_by_name": e.requested_by_name, "requested_at": e.created_at, "updated_at": e.updated_at,
            "decided_by_name": e.decided_by_name, "decided_at": e.decided_at, "decision_notes": e.decision_notes,
            "decision_conditions": e.decision_conditions or []}


def _fmt(v: Any) -> str | None:
    if v is None or v == "":
        return None
    if isinstance(v, float):
        return f"{v:,.2f}".rstrip("0").rstrip(".")
    return str(v)


def failing_rules(rules: list[dict[str, Any]] | None, hard_only: bool = False) -> list[dict[str, Any]]:
    return [r for r in rules or [] if r.get("status") == "FAIL" and (not hard_only or r.get("severity") == "HARD")]


def suggestions(app: LoanApplication, rules: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Failing rules that have no open (pending or approved) exception yet, pre-filled for a request."""
    covered = {e.rule_code for e in app.exceptions if e.status in OPEN and e.rule_code}
    return [{"rule_code": r["code"], "title": r["description"], "severity": r.get("severity"),
             "category": "PRICING" if r["code"].startswith("PRICING") else "POLICY",
             "policy_requirement": _fmt(r.get("limit")), "actual_value": _fmt(r.get("actual")),
             "policy_ref": r.get("policy_ref")}
            for r in failing_rules(rules) if r["code"] not in covered]


def coverage(app: LoanApplication, rules: list[dict[str, Any]] | None) -> dict[str, list]:
    """How the hard-limit breaches at a set of terms are covered by exceptions."""
    by_rule: dict[str, list[CreditException]] = {}
    for e in app.exceptions:
        if e.rule_code:
            by_rule.setdefault(e.rule_code, []).append(e)
    uncovered, awaiting, rejected = [], [], []
    for r in failing_rules(rules, hard_only=True):
        states = {e.status for e in by_rule.get(r["code"], [])}
        if "APPROVED" in states:
            continue
        if "PENDING" in states:
            awaiting.append(r)
        elif "REJECTED" in states:
            rejected.append(r)
        else:
            uncovered.append(r)
    pending = [e for e in app.exceptions if e.status == "PENDING"]
    return {"uncovered": uncovered, "awaiting": awaiting, "rejected": rejected, "pending": pending}


def _clean_list(values: Any) -> list[str]:
    return [str(v).strip() for v in values or [] if v and str(v).strip()]


def _email_ids(app: LoanApplication, ids: Any) -> list[int]:
    valid = {m.id for m in app.emails}
    out = []
    for i in ids or []:
        try:
            if int(i) in valid:
                out.append(int(i))
        except (TypeError, ValueError):
            continue
    return out


def request_exception(db: Session, app: LoanApplication, user: User, data: dict[str, Any]) -> CreditException:
    if app.status != "UNDER_ANALYSIS" or app.assigned_analyst_id != user.id:
        raise PermissionError("Only the assigned analyst can request exceptions while the application is under analysis")
    title = (data.get("title") or "").strip()
    justification = (data.get("justification") or "").strip()
    if not title:
        raise ExceptionError("Describe the exception")
    if len(justification) < 20:
        raise ExceptionError("Justify the exception (at least 20 characters)")
    category = data.get("category") or "POLICY"
    if category not in CATEGORIES:
        raise ExceptionError("Invalid exception category")
    rule_code = (data.get("rule_code") or "").strip() or None
    if rule_code and any(e.rule_code == rule_code and e.status in OPEN for e in app.exceptions):
        raise ExceptionError("An exception for this rule is already pending or approved")
    exc = CreditException(application_id=app.id, rule_code=rule_code, category=category,
                          severity=data.get("severity") if data.get("severity") in ("HARD", "SOFT") else None,
                          title=title[:300], policy_requirement=(data.get("policy_requirement") or None),
                          actual_value=(data.get("actual_value") or None), justification=justification,
                          mitigants=(data.get("mitigants") or "").strip() or None,
                          supporting_email_ids=_email_ids(app, data.get("supporting_email_ids")),
                          status="PENDING", requested_by_id=user.id, requested_by_name=user.full_name)
    db.add(exc)
    app.exceptions.append(exc)
    db.flush()
    return exc


def update_exception(app: LoanApplication, exc: CreditException, user: User, data: dict[str, Any]) -> None:
    if app.status != "UNDER_ANALYSIS" or app.assigned_analyst_id != user.id:
        raise PermissionError("Only the assigned analyst can edit exceptions while the application is under analysis")
    if exc.status != "PENDING":
        raise ExceptionError("Only pending exceptions can be edited")
    if "justification" in data:
        justification = (data.get("justification") or "").strip()
        if len(justification) < 20:
            raise ExceptionError("Justify the exception (at least 20 characters)")
        exc.justification = justification
    if "title" in data and (data.get("title") or "").strip():
        exc.title = data["title"].strip()[:300]
    if "mitigants" in data:
        exc.mitigants = (data.get("mitigants") or "").strip() or None
    if "supporting_email_ids" in data:
        exc.supporting_email_ids = _email_ids(app, data.get("supporting_email_ids"))


def withdraw_exception(app: LoanApplication, exc: CreditException, user: User) -> None:
    if app.status != "UNDER_ANALYSIS" or app.assigned_analyst_id != user.id:
        raise PermissionError("Only the assigned analyst can withdraw exceptions while the application is under analysis")
    if exc.status != "PENDING":
        raise ExceptionError("Only pending exceptions can be withdrawn")
    exc.status = "WITHDRAWN"


def decide_exception(db: Session, app: LoanApplication, exc: CreditException, user: User, decision: str,
                     notes: str | None, conditions: Any = None) -> None:
    if not user.has_role(authority_role(db)):
        raise PermissionError("Only the exception authority can decide policy exceptions")
    if app.status not in ("UNDER_ANALYSIS", "PENDING_APPROVAL"):
        raise ExceptionError("Exceptions can be decided while the application is under analysis or pending approval")
    if exc.status != "PENDING":
        raise ExceptionError("This exception has already been decided or withdrawn")
    if decision not in ("APPROVED", "REJECTED"):
        raise ExceptionError("Decision must be APPROVED or REJECTED")
    notes = (notes or "").strip() or None
    if decision == "REJECTED" and not notes:
        raise ExceptionError("Give the reason for rejecting the exception")
    exc.status, exc.decision_notes = decision, notes
    exc.decision_conditions = _clean_list(conditions) if decision == "APPROVED" else []
    exc.decided_by_id, exc.decided_by_name, exc.decided_at = user.id, user.full_name, utcnow()


def grant_at_approval(db: Session, app: LoanApplication, user: User, rules: list[dict[str, Any]], notes: str | None):
    """The exception authority approving the facility may grant exceptions for breaches no one requested."""
    created = []
    for r in coverage(app, rules)["uncovered"]:
        e = CreditException(application_id=app.id, rule_code=r["code"], category="POLICY", severity=r.get("severity"),
                            title=r["description"], policy_requirement=_fmt(r.get("limit")),
                            actual_value=_fmt(r.get("actual")),
                            justification=notes or "Granted by the approving authority at final approval.",
                            status="APPROVED", requested_by_id=user.id, requested_by_name=user.full_name,
                            decided_by_id=user.id, decided_by_name=user.full_name, decided_at=utcnow(),
                            decision_notes="Granted at final approval")
        db.add(e)
        app.exceptions.append(e)
        created.append(e)
    db.flush()
    return created
