"""Retail loan origination workflow (state machine).

    DRAFT --submit--> SUBMITTED --(Credit Overview Agent)--> PENDING_ASSIGNMENT
    PENDING_ASSIGNMENT --assign (Head of Credit)--> UNDER_ANALYSIS
    UNDER_ANALYSIS --recommend (Credit Analyst)--> PENDING_APPROVAL
    PENDING_APPROVAL --approve (approving authority)--> CONTRACT_PREPARATION --(Contract Agent)
    CONTRACT_PREPARATION --submit_to_qc (originator, signed contracts)--> PENDING_QC --(QC Agent)
    PENDING_QC --qc_clear (Credit QC)--> PENDING_EXECUTION --execute (Operations)--> EXECUTED
    PENDING_QC --qc_return--> QC_RETURNED --submit_to_qc--> PENDING_QC
    PENDING_ASSIGNMENT/UNDER_ANALYSIS/PENDING_APPROVAL --return_for_info--> RETURNED_FOR_INFO --submit--> ...
    PENDING_APPROVAL --decline--> REJECTED ;  PENDING_APPROVAL --send_back_to_analyst--> UNDER_ANALYSIS
"""
from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.core.security import ORIGINATOR_ROLES, Role
from app.models import CreditException, LoanApplication, User, WorkflowEvent
from app.services import exceptions as exc_svc
from app.services.audit import audit, notify_role, notify_users
from app.services.calculators import compute_metrics
from app.services.policy_engine import build_context, evaluate_rules
from app.services.settings_service import get_setting


class WorkflowError(ValueError):
    pass


STATUS_LABELS = {
    "DRAFT": "Draft",
    "SUBMITTED": "Submitted - AI review in progress",
    "PENDING_ASSIGNMENT": "Pending assignment (Head of Credit)",
    "UNDER_ANALYSIS": "Under credit analysis",
    "PENDING_APPROVAL": "Pending final approval",
    "RETURNED_FOR_INFO": "Returned to originator for information",
    "CONTRACT_PREPARATION": "Approved - contract preparation & signing",
    "PENDING_QC": "Pending credit quality control",
    "QC_RETURNED": "Returned by quality control",
    "PENDING_EXECUTION": "Pending execution (Operations)",
    "EXECUTED": "Executed / disbursed",
    "REJECTED": "Declined",
    "CANCELLED": "Cancelled",
}
FINAL_STATUSES = {"EXECUTED", "REJECTED", "CANCELLED"}
STAGE_ORDER = ["DRAFT", "SUBMITTED", "PENDING_ASSIGNMENT", "UNDER_ANALYSIS", "PENDING_APPROVAL",
               "CONTRACT_PREPARATION", "PENDING_QC", "PENDING_EXECUTION", "EXECUTED"]

ORIGINATOR = "ORIGINATOR"
ANALYST = "ASSIGNED_ANALYST"
APPROVER = "APPROVER"

ACTIONS: dict[str, dict[str, Any]] = {
    "submit": {"label": "Submit application", "from": {"DRAFT", "RETURNED_FOR_INFO"}, "actors": {ORIGINATOR},
               "notes": False, "style": "primary"},
    "assign": {"label": "Assign to analyst", "from": {"PENDING_ASSIGNMENT", "UNDER_ANALYSIS"},
               "actors": {Role.HEAD_OF_CREDIT}, "notes": False, "style": "primary"},
    "recommend": {"label": "Submit recommendation", "from": {"UNDER_ANALYSIS"}, "actors": {ANALYST},
                  "notes": False, "style": "primary"},
    "approve": {"label": "Approve", "from": {"PENDING_APPROVAL"}, "actors": {APPROVER}, "notes": False,
                "style": "success"},
    "decline": {"label": "Decline", "from": {"PENDING_APPROVAL"}, "actors": {APPROVER}, "notes": True,
                "style": "danger"},
    "send_back_to_analyst": {"label": "Send back to analyst", "from": {"PENDING_APPROVAL"}, "actors": {APPROVER},
                             "notes": True, "style": "secondary"},
    "return_for_info": {"label": "Return to originator", "from": {"PENDING_ASSIGNMENT", "UNDER_ANALYSIS",
                                                                   "PENDING_APPROVAL"},
                        "actors": {Role.HEAD_OF_CREDIT, ANALYST, APPROVER}, "notes": True, "style": "warning"},
    "submit_to_qc": {"label": "Submit to Quality Control", "from": {"CONTRACT_PREPARATION", "QC_RETURNED"},
                     "actors": {ORIGINATOR}, "notes": False, "style": "primary"},
    "qc_clear": {"label": "Clear QC - send to Operations", "from": {"PENDING_QC"}, "actors": {Role.CREDIT_QC},
                 "notes": False, "style": "success"},
    "qc_return": {"label": "Return to originator", "from": {"PENDING_QC"}, "actors": {Role.CREDIT_QC},
                  "notes": True, "style": "warning"},
    "execute": {"label": "Execute & disburse", "from": {"PENDING_EXECUTION"}, "actors": {Role.OPERATIONS},
                "notes": False, "style": "success"},
    "ops_return": {"label": "Return to QC", "from": {"PENDING_EXECUTION"}, "actors": {Role.OPERATIONS},
                   "notes": True, "style": "warning"},
    "cancel": {"label": "Cancel application", "from": {"DRAFT", "RETURNED_FOR_INFO"}, "actors": {ORIGINATOR, Role.ADMIN},
               "notes": True, "style": "danger"},
}


# ------------------------------------------------------------------ access ---

def is_originator_of(app: LoanApplication, user: User) -> bool:
    if app.created_by_id == user.id:
        return True
    return bool(user.branch and app.branch == user.branch and user.has_role(*ORIGINATOR_ROLES))


def can_view(app: LoanApplication, user: User) -> bool:
    if user.has_role(Role.ADMIN, Role.AUDITOR, Role.HEAD_OF_CREDIT, Role.CHIEF_CREDIT_OFFICER, Role.CREDIT_QC,
                     Role.OPERATIONS, Role.CREDIT_ANALYST):
        return True
    return is_originator_of(app, user)


def _actor_ok(actor: str, app: LoanApplication, user: User) -> bool:
    if actor == ORIGINATOR:
        return is_originator_of(app, user)
    if actor == ANALYST:
        return app.assigned_analyst_id == user.id and user.has_role(Role.CREDIT_ANALYST)
    if actor == APPROVER:
        return bool(app.approver_role) and user.has_role(app.approver_role)
    return user.has_role(actor)


def _cancel_blocked(app: LoanApplication, user: User, wf: dict[str, Any] | None) -> bool:
    """Originators may cancel only when the institution allows it; administrators always may."""
    return bool(wf) and not wf.get("allow_originator_cancel", True) and not user.has_role(Role.ADMIN)


def available_actions(app: LoanApplication, user: User, wf: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    out = []
    for key, spec in ACTIONS.items():
        if key == "cancel" and _cancel_blocked(app, user, wf):
            continue
        if app.status in spec["from"] and any(_actor_ok(a, app, user) for a in spec["actors"]):
            out.append({"action": key, "label": spec["label"], "requires_notes": spec["notes"], "style": spec["style"]})
    return out


def queue_filter(user: User, exception_role: str | None = None):
    """SQLAlchemy condition for the user's work queue."""
    from sqlalchemy import and_, exists, false, or_

    conds = []
    if user.has_role(*ORIGINATOR_ROLES):
        conds.append(and_(LoanApplication.created_by_id == user.id,
                          LoanApplication.status.in_(["DRAFT", "RETURNED_FOR_INFO", "CONTRACT_PREPARATION",
                                                      "QC_RETURNED"])))
    if user.has_role(Role.HEAD_OF_CREDIT):
        conds.append(LoanApplication.status == "PENDING_ASSIGNMENT")
    if user.has_role(Role.CREDIT_ANALYST):
        conds.append(and_(LoanApplication.status == "UNDER_ANALYSIS", LoanApplication.assigned_analyst_id == user.id))
    approver_roles = [r for r in (user.roles or [])]
    conds.append(and_(LoanApplication.status == "PENDING_APPROVAL", LoanApplication.approver_role.in_(approver_roles)))
    if user.has_role(Role.CREDIT_QC):
        conds.append(LoanApplication.status == "PENDING_QC")
    if user.has_role(Role.OPERATIONS):
        conds.append(LoanApplication.status == "PENDING_EXECUTION")
    if exception_role and user.has_role(exception_role):
        conds.append(and_(LoanApplication.status.in_(["UNDER_ANALYSIS", "PENDING_APPROVAL"]),
                          exists().where(CreditException.application_id == LoanApplication.id,
                                         CreditException.status == "PENDING")))
    return or_(*conds) if conds else false()


# ----------------------------------------------------------------- helpers ---

def approver_role_for(db: Session, amount: float) -> str:
    tiers = get_setting(db, "workflow").get("approval_authority") or []
    for tier in tiers:
        limit = tier.get("up_to_amount")
        if limit in (None, "") or amount <= float(limit):
            return tier["role"]
    return Role.CHIEF_CREDIT_OFFICER


def _event(db: Session, app: LoanApplication, action: str, from_status: str | None, to_status: str | None,
           user: User | None, notes: str | None = None, payload: dict | None = None, actor_name: str | None = None):
    role = None
    if user:
        spec_actors = ACTIONS.get(action, {}).get("actors", set())
        role = next((r for r in (user.roles or []) if r in spec_actors or r == app.approver_role), (user.roles or [None])[0])
    db.add(WorkflowEvent(application_id=app.id, action=action, from_status=from_status, to_status=to_status,
                         actor_id=user.id if user else None, actor_name=actor_name or (user.full_name if user else "System"),
                         actor_role=role, notes=notes, payload=payload))


def _move(app: LoanApplication, status: str) -> None:
    app.status = status
    app.stage_entered_at = utcnow()


def _link(app: LoanApplication) -> str:
    return f"/applications/{app.id}"


def validate_for_submission(app: LoanApplication) -> list[str]:
    d = app.data or {}
    c, e, loan = d.get("customer") or {}, d.get("employment") or {}, d.get("loan") or {}
    problems = []
    for label, value in [("Customer full name", c.get("full_name")), ("National ID", c.get("national_id")),
                         ("Date of birth", c.get("date_of_birth")), ("Mobile number", c.get("mobile")),
                         ("Employment type", e.get("employment_type")),
                         ("Monthly net income", e.get("monthly_net_salary")),
                         ("Loan amount", loan.get("amount")), ("Tenor", loan.get("tenor_months")),
                         ("Loan purpose", loan.get("purpose"))]:
        if value in (None, "", 0):
            problems.append(f"{label} is required")
    for f in ((app.product_snapshot or {}).get("config") or {}).get("custom_fields") or []:
        if f.get("required") and (d.get("extra") or {}).get(f["key"]) in (None, ""):
            problems.append(f"{f['label']} is required")
    return problems


def refresh_metrics(db: Session, app: LoanApplication) -> None:
    ctx = build_context(app, get_setting(db, "institution"))
    app.metrics = ctx["metrics"]
    app.rule_results = evaluate_rules(ctx, (app.product_snapshot or {}).get("config") or {})


# ------------------------------------------------------------------ engine ---

def perform(db: Session, app: LoanApplication, action: str, user: User, payload: dict[str, Any] | None = None,
            ip: str | None = None) -> list[tuple[str, int]]:
    """Execute a workflow action. Returns background jobs to dispatch after commit."""
    payload = payload or {}
    spec = ACTIONS.get(action)
    if spec is None:
        raise WorkflowError(f"Unknown action '{action}'")
    if app.status not in spec["from"]:
        raise WorkflowError(f"Action '{spec['label']}' is not allowed while the application is "
                            f"'{STATUS_LABELS.get(app.status, app.status)}'")
    if not any(_actor_ok(a, app, user) for a in spec["actors"]):
        raise PermissionError("You are not authorised to perform this action on this application")
    notes = (payload.get("notes") or "").strip() or None
    if spec["notes"] and not notes:
        raise WorkflowError("Notes are required for this action")

    wf = get_setting(db, "workflow")
    if action == "cancel" and _cancel_blocked(app, user, wf):
        raise PermissionError("Only an administrator can cancel applications")
    from_status = app.status
    jobs: list[tuple[str, int]] = []
    event_payload: dict[str, Any] = {}

    if action == "submit":
        problems = validate_for_submission(app)
        if problems:
            raise WorkflowError("Application is incomplete: " + "; ".join(problems))
        refresh_metrics(db, app)
        app.submitted_at = app.submitted_at or utcnow()
        app.ai_overview_status = "PENDING"
        _move(app, "SUBMITTED")
        jobs.append(("credit_overview", app.id))

    elif action == "assign":
        if wf.get("require_ai_overview_before_assignment") and app.ai_overview_status != "COMPLETED":
            raise WorkflowError("The AI credit overview must finish before the application can be assigned")
        analyst = db.get(User, int(payload.get("analyst_id") or 0))
        if not analyst or not analyst.is_active or not analyst.has_role(Role.CREDIT_ANALYST):
            raise WorkflowError("Select an active credit analyst")
        app.assigned_analyst_id = analyst.id
        event_payload = {"analyst_id": analyst.id, "analyst_name": analyst.full_name}
        _move(app, "UNDER_ANALYSIS")
        notify_users(db, [analyst], f"Application {app.reference} assigned to you",
                     f"{app.customer_name} - {app.product_code} {app.currency} {app.requested_amount:,.2f}", _link(app))

    elif action == "recommend":
        rec = payload.get("recommendation")
        if rec not in ("APPROVE", "APPROVE_WITH_CONDITIONS", "DECLINE"):
            raise WorkflowError("Recommendation must be APPROVE, APPROVE_WITH_CONDITIONS or DECLINE")
        comments = (payload.get("comments") or "").strip()
        if len(comments) < 20:
            raise WorkflowError("Analyst comments are required (at least 20 characters)")
        terms = _terms(payload.get("proposed_terms") or {}, app)
        cfg = (app.product_snapshot or {}).get("config") or {}
        ctx = build_context(app, get_setting(db, "institution"), terms)
        rules = evaluate_rules(ctx, cfg)
        if rec != "DECLINE":
            cov = exc_svc.coverage(app, rules)
            if cov["rejected"]:
                raise WorkflowError("The exception authority rejected the exception for: " +
                                    ", ".join(r["description"] for r in cov["rejected"]) +
                                    ". Change the terms so the rule passes, or recommend a decline.")
            if cov["uncovered"]:
                raise WorkflowError("The proposed terms breach hard policy limits. Request an exception for: " +
                                    ", ".join(r["description"] for r in cov["uncovered"]))
        open_exc = [e for e in app.exceptions if e.status in exc_svc.OPEN]
        embedded = [m.id for m in app.emails if m.include_in_study]
        app.analyst_review = {
            "recommendation": rec, "comments": comments, "proposed_terms": terms,
            "conditions": [c.strip() for c in payload.get("conditions") or [] if c and c.strip()],
            "policy_exceptions": [e.title for e in open_exc], "exception_ids": [e.id for e in open_exc],
            "embedded_email_ids": embedded,
            "ai_agreement": payload.get("ai_agreement"), "metrics_at_terms": ctx["metrics"],
            "rule_results_at_terms": rules, "analyst_id": user.id, "analyst_name": user.full_name,
            "submitted_at": utcnow().isoformat(),
        }
        app.approver_role = approver_role_for(db, terms["amount"])
        event_payload = {"recommendation": rec, "terms": terms, "approver_role": app.approver_role}
        _move(app, "PENDING_APPROVAL")
        notify_role(db, app.approver_role, f"Application {app.reference} awaiting your decision",
                    f"Analyst recommendation: {rec.replace('_', ' ').title()}", _link(app))

    elif action == "approve":
        review = app.analyst_review or {}
        terms = _terms(payload.get("terms") or review.get("proposed_terms") or {}, app)
        conditions = payload.get("conditions")
        if conditions is None:
            conditions = review.get("conditions") or []
        ctx = build_context(app, get_setting(db, "institution"), terms)
        rules = evaluate_rules(ctx, (app.product_snapshot or {}).get("config") or {})
        cov = exc_svc.coverage(app, rules)
        authority = exc_svc.authority_role(db)
        if cov["pending"]:
            raise WorkflowError(f"{len(cov['pending'])} policy exception(s) are awaiting a decision by the "
                                f"{authority.replace('_', ' ').title()}")
        if cov["rejected"]:
            raise WorkflowError("The exception for " + ", ".join(r["description"] for r in cov["rejected"]) +
                                " was rejected. Change the terms, send the file back to the analyst or decline.")
        if cov["uncovered"]:
            if not user.has_role(authority):
                raise WorkflowError("The approved terms breach hard policy limits (" +
                                    ", ".join(r["description"] for r in cov["uncovered"]) +
                                    "). Send the file back to the analyst to request an exception.")
            if not payload.get("exceptions_acknowledged"):
                raise WorkflowError("The approved terms breach hard policy limits (" +
                                    ", ".join(r["description"] for r in cov["uncovered"]) +
                                    "). Grant the policy exceptions to approve.")
            exc_svc.grant_at_approval(db, app, user, rules, notes)
        approved_exc = [e for e in app.exceptions if e.status == "APPROVED"]
        conditions = [c.strip() for c in conditions if c and c.strip()]
        for e in approved_exc:
            conditions += [c for c in e.decision_conditions or [] if c not in conditions]
        app.approval = {
            "decision": "APPROVED", "terms": terms, "conditions": conditions,
            "comments": notes, "exceptions": [e.title for e in approved_exc],
            "exception_ids": [e.id for e in approved_exc],
            "approved_by_id": user.id, "approved_by_name": user.full_name, "approver_role": app.approver_role,
            "approved_at": utcnow().isoformat(),
        }
        app.metrics, app.rule_results = ctx["metrics"], rules
        app.decided_at = utcnow()
        app.contracts_status = "PENDING"
        event_payload = {"terms": terms, "exceptions": app.approval["exceptions"]}
        _move(app, "CONTRACT_PREPARATION")
        jobs.append(("contracts", app.id))
        notify_users(db, [app.created_by], f"Application {app.reference} approved",
                     "Contracts are being prepared. Print, sign with the customer and upload the signed copies.",
                     _link(app))

    elif action == "decline":
        app.approval = {"decision": "DECLINED", "comments": notes, "approved_by_id": user.id,
                        "approved_by_name": user.full_name, "approver_role": app.approver_role,
                        "approved_at": utcnow().isoformat()}
        app.decided_at = utcnow()
        _lapse_exceptions(app, "Application declined")
        _move(app, "REJECTED")
        notify_users(db, [app.created_by], f"Application {app.reference} declined", notes or "", _link(app))

    elif action == "send_back_to_analyst":
        _move(app, "UNDER_ANALYSIS")
        notify_users(db, [app.assigned_analyst], f"Application {app.reference} sent back for re-analysis",
                     notes or "", _link(app))

    elif action == "return_for_info":
        app.return_count += 1
        app.return_notes = [*(app.return_notes or []), {"stage": from_status, "by": user.full_name, "notes": notes,
                                                         "at": utcnow().isoformat()}]
        _move(app, "RETURNED_FOR_INFO")
        notify_users(db, [app.created_by], f"Application {app.reference} returned for information", notes or "",
                     _link(app))

    elif action == "submit_to_qc":
        active = [c for c in app.contracts if c.status != "SUPERSEDED"]
        if app.contracts_status in ("PENDING", "RUNNING"):
            raise WorkflowError("Contracts are still being generated. Please wait.")
        if wf.get("require_signed_contracts_for_qc", True):
            missing = [c.template_name for c in active if c.requires_signature and not c.signed_document_id]
            if missing:
                raise WorkflowError("Upload the signed copy of: " + ", ".join(missing))
        if app.qc_review and app.qc_review.get("decision") == "RETURNED":
            app.qc_review = {**app.qc_review, "decision": None}
        app.qc_status = "PENDING"
        _move(app, "PENDING_QC")
        jobs.append(("qc_precheck", app.id))
        notify_role(db, Role.CREDIT_QC, f"Application {app.reference} submitted for QC review",
                    f"{app.customer_name} - {app.product_code}", _link(app))

    elif action == "qc_return":
        app.return_count += 1
        app.qc_review = {**(app.qc_review or {}), "decision": "RETURNED", "decision_notes": notes,
                         "decided_by": user.full_name, "decided_at": utcnow().isoformat()}
        app.return_notes = [*(app.return_notes or []), {"stage": from_status, "by": user.full_name, "notes": notes,
                                                         "at": utcnow().isoformat()}]
        _move(app, "QC_RETURNED")
        notify_users(db, [app.created_by], f"QC returned application {app.reference}", notes or "", _link(app))
        qc_returns = sum(1 for r in app.return_notes if r.get("stage") == "PENDING_QC")
        limit = int(wf.get("max_qc_returns_before_escalation") or 0)
        if limit and qc_returns >= limit:
            notify_role(db, Role.HEAD_OF_CREDIT.value, f"Escalation: {app.reference} returned by QC {qc_returns} times",
                        f"{app.customer_name}. Latest notes: {notes or ''}", _link(app))
            event_payload = {"escalated": True, "qc_returns": qc_returns}

    elif action == "qc_clear":
        if app.qc_status in ("PENDING", "RUNNING"):
            raise WorkflowError("The QC pre-check is still running. Please wait.")
        open_items = [i for i in (app.qc_review or {}).get("items", [])
                      if i["status"] != "PASS" and i.get("officer_status") not in ("PASS", "WAIVED")]
        if open_items:
            raise WorkflowError(f"{len(open_items)} checklist item(s) are unresolved. Mark each as verified "
                                f"or waived (with justification), or return the file.")
        app.qc_review = {**(app.qc_review or {}), "decision": "CLEARED", "decision_notes": notes,
                         "decided_by": user.full_name, "decided_at": utcnow().isoformat()}
        _move(app, "PENDING_EXECUTION")
        notify_role(db, Role.OPERATIONS, f"Application {app.reference} ready for execution",
                    f"{app.customer_name} - {app.currency} {(app.approval or {}).get('terms', {}).get('amount', 0):,.2f}",
                    _link(app))

    elif action == "execute":
        from app.integrations.clients import CoreBankingClient, IntegrationError

        terms = (app.approval or {}).get("terms") or {}
        account = (payload.get("loan_account_number") or "").strip()
        booking: dict[str, Any] = {}
        if not account:
            try:
                booking = CoreBankingClient(db).book_loan({"reference": app.reference, "cif": app.cif,
                                                          "national_id": app.national_id, **terms})
                account = booking.get("loan_account_number", "")
            except IntegrationError as exc:
                raise WorkflowError(f"Core banking booking failed: {exc}. Enter the account number manually.") from exc
        disb_date = payload.get("disbursement_date") or date.today().isoformat()
        amount = float(payload.get("disbursed_amount") or app.metrics.get("net_disbursement") or terms.get("amount") or 0)
        app.execution = {"loan_account_number": account, "disbursement_date": disb_date, "disbursed_amount": amount,
                         "disbursement_account": payload.get("disbursement_account"), "notes": notes,
                         "executed_by": user.full_name, "booking_response": booking,
                         "executed_at": utcnow().isoformat()}
        app.executed_at = utcnow()
        event_payload = {"loan_account_number": account, "disbursed_amount": amount}
        _move(app, "EXECUTED")
        notify_users(db, [app.created_by], f"Loan {app.reference} executed",
                     f"Loan account {account}, disbursed {app.currency} {amount:,.2f}", _link(app))

    elif action == "ops_return":
        app.qc_review = {**(app.qc_review or {}), "decision": None}
        _move(app, "PENDING_QC")
        notify_role(db, Role.CREDIT_QC, f"Operations returned {app.reference} to QC", notes or "", _link(app))

    elif action == "cancel":
        _lapse_exceptions(app, "Application cancelled")
        _move(app, "CANCELLED")

    _event(db, app, action, from_status, app.status, user, notes, event_payload or None)
    audit(db, user, f"application.{action}", "application", app.id,
          {"reference": app.reference, "from": from_status, "to": app.status}, ip)
    return jobs


def _lapse_exceptions(app: LoanApplication, reason: str) -> None:
    for e in app.exceptions:
        if e.status == "PENDING":
            e.status, e.decision_notes = "WITHDRAWN", reason


def _terms(raw: dict[str, Any], app: LoanApplication) -> dict[str, Any]:
    loan = (app.data or {}).get("loan") or {}
    pricing = ((app.product_snapshot or {}).get("config") or {}).get("pricing") or {}
    try:
        amount = float(raw.get("amount") or loan.get("amount") or app.requested_amount)
        tenor = int(raw.get("tenor_months") or loan.get("tenor_months") or app.tenor_months)
        rate_raw = raw.get("interest_rate")
        if rate_raw in (None, ""):
            rate_raw = loan.get("interest_rate")
        if rate_raw in (None, ""):
            rate_raw = pricing.get("interest_rate", 0)
        rate = float(rate_raw)
    except (TypeError, ValueError) as exc:
        raise WorkflowError("Invalid loan terms") from exc
    if amount <= 0 or tenor <= 0 or rate < 0:
        raise WorkflowError("Loan terms must be positive")
    return {"amount": round(amount, 2), "tenor_months": tenor, "interest_rate": round(rate, 4)}


def after_intake(db: Session, application_id: int) -> None:
    """Called when the Credit Overview Agent finished (or failed) after submission."""
    app = db.get(LoanApplication, application_id)
    if app is None or app.status != "SUBMITTED":
        return
    if not app.metrics:
        refresh_metrics(db, app)
    target = "UNDER_ANALYSIS" if app.assigned_analyst_id else "PENDING_ASSIGNMENT"
    _move(app, target)
    note = {"COMPLETED": "AI credit overview completed.",
            "FAILED": "AI credit overview failed - manual review required."}.get(app.ai_overview_status, None)
    _event(db, app, "ai_review", "SUBMITTED", target, None, note, actor_name="Credit Overview Agent")
    if target == "UNDER_ANALYSIS":
        notify_users(db, [app.assigned_analyst], f"Application {app.reference} resubmitted",
                     "The originator responded to the information request.", _link(app))
    else:
        notify_role(db, Role.HEAD_OF_CREDIT, f"New application {app.reference} awaiting assignment",
                    f"{app.customer_name} - {app.product_code} {app.currency} {app.requested_amount:,.2f}", _link(app))
    db.commit()


def overdue(db: Session, app: LoanApplication) -> bool:
    if app.status in FINAL_STATUSES or not app.stage_entered_at:
        return False
    hours = get_setting(db, "workflow").get("sla_hours", {}).get(app.status)
    if not hours:
        return False
    return (utcnow() - app.stage_entered_at).total_seconds() > float(hours) * 3600


def users_with_role(db: Session, role: str) -> list[User]:
    return [u for u in db.scalars(select(User).where(User.is_active.is_(True))).all() if role in (u.roles or [])]
