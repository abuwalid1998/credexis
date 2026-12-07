"""Management reports: decisions, disbursements, arrears, process delays and policy exceptions.

Reports read the applications that match the filters (product, branch, period)
and compute figures in Python, so they work the same on PostgreSQL and SQLite.
Repayment status (days past due) comes from the core banking system and is
cached in ``loan_performance``; it is refreshed in the background.
"""
from __future__ import annotations

import csv
import io
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.core.security import ROLE_LABELS
from app.models import CreditException, LoanApplication, LoanPerformance, SystemSetting
from app.services.settings_service import get_setting
from app.services.workflow import FINAL_STATUSES, STATUS_LABELS

log = logging.getLogger(__name__)
SYNC_KEY = "loan_performance_sync"


@dataclass
class Filters:
    date_from: date | None = None
    date_to: date | None = None
    product_code: str | None = None
    branch: str | None = None

    def in_period(self, value: datetime | date | None) -> bool:
        if value is None:
            return False
        d = value.date() if isinstance(value, datetime) else value
        return (self.date_from is None or d >= self.date_from) and (self.date_to is None or d <= self.date_to)

    def as_dict(self) -> dict[str, Any]:
        return {"date_from": self.date_from, "date_to": self.date_to, "product_code": self.product_code,
                "branch": self.branch}


def _apps(db: Session, f: Filters, statuses: list[str] | None = None) -> list[LoanApplication]:
    stmt = select(LoanApplication).where(LoanApplication.status != "DRAFT")
    if f.product_code:
        stmt = stmt.where(LoanApplication.product_code == f.product_code)
    if f.branch:
        stmt = stmt.where(LoanApplication.branch == f.branch)
    if statuses:
        stmt = stmt.where(LoanApplication.status.in_(statuses))
    return list(db.scalars(stmt.order_by(LoanApplication.id)).unique().all())


def _approved(a: LoanApplication) -> bool:
    return (a.approval or {}).get("decision") == "APPROVED"


def _declined(a: LoanApplication) -> bool:
    return a.status == "REJECTED"


def _terms(a: LoanApplication) -> dict[str, Any]:
    return (a.approval or {}).get("terms") or {}


def _hours(start: datetime | None, end: datetime | None) -> float | None:
    if not start or not end:
        return None
    return round((end - start).total_seconds() / 3600, 1)


def _avg(values: list[float | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return round(sum(vals) / len(vals), 1) if vals else None


def _base(a: LoanApplication) -> dict[str, Any]:
    return {"id": a.id, "reference": a.reference, "customer_name": a.customer_name, "national_id": a.national_id,
            "product_code": a.product_code, "product_name": (a.product_snapshot or {}).get("name"),
            "branch": a.branch, "originator": a.created_by.full_name if a.created_by else None,
            "analyst": a.assigned_analyst.full_name if a.assigned_analyst else None, "currency": a.currency,
            "requested_amount": a.requested_amount, "status": a.status, "status_label": STATUS_LABELS.get(a.status),
            "submitted_at": a.submitted_at}


# ------------------------------------------------------------------ reports ---

def approved_report(db: Session, f: Filters) -> list[dict[str, Any]]:
    rows = []
    for a in _apps(db, f):
        if not _approved(a) or not f.in_period(a.decided_at):
            continue
        t, ap, ex = _terms(a), a.approval or {}, a.execution or {}
        rows.append({**_base(a), "approved_amount": t.get("amount"), "tenor_months": t.get("tenor_months"),
                     "interest_rate": t.get("interest_rate"), "installment": (a.metrics or {}).get("installment"),
                     "approved_by": ap.get("approved_by_name"),
                     "approver_role": ROLE_LABELS.get(ap.get("approver_role"), ap.get("approver_role")),
                     "decided_at": a.decided_at, "exceptions": len(ap.get("exception_ids") or ap.get("exceptions") or []),
                     "conditions": len(ap.get("conditions") or []),
                     "hours_to_decision": _hours(a.submitted_at, a.decided_at),
                     "executed_at": a.executed_at, "disbursed_amount": ex.get("disbursed_amount"),
                     "loan_account_number": ex.get("loan_account_number")})
    return sorted(rows, key=lambda r: r["decided_at"], reverse=True)


def declined_report(db: Session, f: Filters) -> list[dict[str, Any]]:
    rows = []
    for a in _apps(db, f, ["REJECTED"]):
        if not f.in_period(a.decided_at):
            continue
        ap, review = a.approval or {}, a.analyst_review or {}
        failed = [r["description"] for r in (review.get("rule_results_at_terms") or a.rule_results or [])
                  if r.get("status") == "FAIL" and r.get("severity") == "HARD"]
        rows.append({**_base(a), "declined_by": ap.get("approved_by_name"),
                     "approver_role": ROLE_LABELS.get(ap.get("approver_role"), ap.get("approver_role")),
                     "decided_at": a.decided_at, "reason": ap.get("comments"),
                     "analyst_recommendation": review.get("recommendation"),
                     "ai_recommendation": (a.ai_overview or {}).get("recommendation"),
                     "ai_risk_rating": (a.ai_overview or {}).get("risk_rating"),
                     "policy_breaches": "; ".join(failed), "hours_to_decision": _hours(a.submitted_at, a.decided_at)})
    return sorted(rows, key=lambda r: r["decided_at"], reverse=True)


def _bucket_labels(db: Session) -> tuple[list[int], list[str]]:
    bounds = sorted(int(b) for b in get_setting(db, "reporting").get("dpd_buckets") or [30, 60, 90])
    labels, low = [], 1
    for b in bounds:
        labels.append(f"{low}-{b} days")
        low = b + 1
    labels.append(f"{low}+ days")
    return bounds, labels


def bucket_of(dpd: int, bounds: list[int], labels: list[str]) -> str | None:
    if dpd <= 0:
        return None
    for b, label in zip(bounds, labels):
        if dpd <= b:
            return label
    return labels[-1]


def portfolio(db: Session, f: Filters) -> list[tuple[LoanApplication, LoanPerformance | None]]:
    """Executed loans (disbursed in the period) with their latest repayment status."""
    apps = [a for a in _apps(db, f, ["EXECUTED"]) if f.date_from is None and f.date_to is None
            or f.in_period(a.executed_at)]
    perf = {p.application_id: p for p in db.scalars(select(LoanPerformance)).all()}
    return [(a, perf.get(a.id)) for a in apps]


def past_due_report(db: Session, f: Filters, bucket: str | None = None, include_current: bool = False):
    bounds, labels = _bucket_labels(db)
    rows = []
    for a, p in portfolio(db, f):
        dpd = p.days_past_due if p else 0
        b = bucket_of(dpd, bounds, labels)
        if (not include_current and not b) or (bucket and b != bucket):
            continue
        ex = a.execution or {}
        rows.append({**_base(a), "loan_account_number": ex.get("loan_account_number"),
                     "disbursed_amount": ex.get("disbursed_amount"), "executed_at": a.executed_at,
                     "days_past_due": dpd, "bucket": b or "Current", "outstanding_balance": p.outstanding_balance if p else None,
                     "overdue_amount": p.overdue_amount if p else 0, "installments_overdue": p.installments_overdue if p else 0,
                     "last_payment_date": p.last_payment_date if p else None, "as_of": p.as_of if p else None,
                     "repayment_status": p.status if p else "UNKNOWN",
                     "exceptions": len((a.approval or {}).get("exception_ids") or [])})
    return sorted(rows, key=lambda r: r["days_past_due"], reverse=True)


def _owner(a: LoanApplication, wf: dict[str, Any]) -> str:
    s = a.status
    if s == "PENDING_ASSIGNMENT":
        return "Head of Credit"
    if s == "UNDER_ANALYSIS":
        return a.assigned_analyst.full_name if a.assigned_analyst else "Credit analyst"
    if s == "PENDING_APPROVAL":
        return ROLE_LABELS.get(a.approver_role, a.approver_role or "Approver")
    if s in ("CONTRACT_PREPARATION", "QC_RETURNED", "RETURNED_FOR_INFO", "DRAFT"):
        return a.created_by.full_name if a.created_by else "Originator"
    if s == "PENDING_QC":
        return "Credit Quality Control"
    if s == "PENDING_EXECUTION":
        return "Operations"
    return "System"


def delayed_report(db: Session, f: Filters) -> list[dict[str, Any]]:
    """In-flight applications that have been at their current stage longer than the SLA."""
    wf = get_setting(db, "workflow")
    sla = wf.get("sla_hours") or {}
    now = utcnow()
    rows = []
    for a in _apps(db, f):
        if a.status in FINAL_STATUSES or not a.stage_entered_at or not sla.get(a.status):
            continue
        hours = (now - a.stage_entered_at).total_seconds() / 3600
        limit = float(sla[a.status])
        if hours <= limit:
            continue
        rows.append({**_base(a), "stage": STATUS_LABELS.get(a.status, a.status), "owner": _owner(a, wf),
                     "stage_entered_at": a.stage_entered_at, "hours_in_stage": round(hours, 1), "sla_hours": limit,
                     "hours_over_sla": round(hours - limit, 1), "return_count": a.return_count})
    return sorted(rows, key=lambda r: r["hours_over_sla"], reverse=True)


def exceptions_report(db: Session, f: Filters, status: str | None = None) -> list[dict[str, Any]]:
    apps = {a.id: a for a in _apps(db, f)}
    stmt = select(CreditException).where(CreditException.application_id.in_(list(apps) or [0]))
    if status:
        stmt = stmt.where(CreditException.status == status)
    rows = []
    for e in db.scalars(stmt.order_by(CreditException.id.desc())).all():
        if not f.in_period(e.created_at):
            continue
        a = apps[e.application_id]
        rows.append({**_base(a), "exception_id": e.id, "title": e.title, "category": e.category, "rule_code": e.rule_code,
                     "severity": e.severity, "policy_requirement": e.policy_requirement, "actual_value": e.actual_value,
                     "exception_status": e.status, "requested_by": e.requested_by_name, "requested_at": e.created_at,
                     "decided_by": e.decided_by_name, "decided_at": e.decided_at, "decision_notes": e.decision_notes,
                     "justification": e.justification,
                     "hours_to_decision": _hours(e.created_at, e.decided_at)})
    return rows


def summary(db: Session, f: Filters) -> dict[str, Any]:
    apps = _apps(db, f)
    approved = [a for a in apps if _approved(a) and f.in_period(a.decided_at)]
    declined = [a for a in apps if _declined(a) and f.in_period(a.decided_at)]
    executed = [a for a in apps if a.status == "EXECUTED" and f.in_period(a.executed_at)]
    submitted = [a for a in apps if f.in_period(a.submitted_at)]
    cancelled = [a for a in apps if a.status == "CANCELLED" and f.in_period(a.updated_at)]
    decided = len(approved) + len(declined)

    def amount(a: LoanApplication) -> float:
        return float(_terms(a).get("amount") or 0)

    def disbursed(a: LoanApplication) -> float:
        return float((a.execution or {}).get("disbursed_amount") or 0)

    # monthly trend (by decision / disbursement month)
    months: dict[str, dict[str, float]] = defaultdict(lambda: {"approved": 0, "declined": 0, "executed": 0,
                                                               "approved_amount": 0.0, "disbursed_amount": 0.0})
    for a in approved:
        m = months[a.decided_at.strftime("%Y-%m")]
        m["approved"] += 1
        m["approved_amount"] += amount(a)
    for a in declined:
        months[a.decided_at.strftime("%Y-%m")]["declined"] += 1
    for a in executed:
        m = months[a.executed_at.strftime("%Y-%m")]
        m["executed"] += 1
        m["disbursed_amount"] += disbursed(a)

    def breakdown(key) -> list[dict[str, Any]]:
        groups: dict[str, dict[str, Any]] = {}
        for a in approved + declined + executed:
            k = key(a) or "(none)"
            groups.setdefault(k, {"key": k, "approved": 0, "declined": 0, "executed": 0, "approved_amount": 0.0,
                                  "disbursed_amount": 0.0})
        for a in approved:
            g = groups[key(a) or "(none)"]
            g["approved"] += 1
            g["approved_amount"] += amount(a)
        for a in declined:
            groups[key(a) or "(none)"]["declined"] += 1
        for a in executed:
            g = groups[key(a) or "(none)"]
            g["executed"] += 1
            g["disbursed_amount"] += disbursed(a)
        for g in groups.values():
            d = g["approved"] + g["declined"]
            g["approval_rate"] = round(g["approved"] / d * 100, 1) if d else None
            g["approved_amount"], g["disbursed_amount"] = round(g["approved_amount"], 2), round(g["disbursed_amount"], 2)
        return sorted(groups.values(), key=lambda g: (-(g["approved"] + g["declined"] + g["executed"]), g["key"]))

    product_names = {a.product_code: (a.product_snapshot or {}).get("name") for a in apps}

    # arrears
    bounds, labels = _bucket_labels(db)
    book = portfolio(db, f)
    buckets = {label: {"bucket": label, "count": 0, "outstanding": 0.0, "overdue": 0.0} for label in labels}
    past_due = 0
    for a, p in book:
        b = bucket_of(p.days_past_due if p else 0, bounds, labels)
        if b:
            past_due += 1
            buckets[b]["count"] += 1
            buckets[b]["outstanding"] = round(buckets[b]["outstanding"] + (p.outstanding_balance or 0), 2)
            buckets[b]["overdue"] = round(buckets[b]["overdue"] + (p.overdue_amount or 0), 2)
    outstanding_total = round(sum((p.outstanding_balance or 0) for _, p in book if p), 2)
    outstanding_pd = round(sum(b["outstanding"] for b in buckets.values()), 2)

    # pipeline & process delays
    in_flight = [a for a in apps if a.status not in FINAL_STATUSES]
    by_stage: dict[str, int] = defaultdict(int)
    for a in in_flight:
        by_stage[a.status] += 1

    exc_rows = exceptions_report(db, f)
    exc_by_status: dict[str, int] = defaultdict(int)
    for r in exc_rows:
        exc_by_status[r["exception_status"]] += 1

    return {
        "filters": f.as_dict(),
        "kpis": {
            "submitted": len(submitted), "approved": len(approved), "declined": len(declined),
            "cancelled": len(cancelled), "executed": len(executed),
            "approval_rate": round(len(approved) / decided * 100, 1) if decided else None,
            "approved_amount": round(sum(amount(a) for a in approved), 2),
            "disbursed_amount": round(sum(disbursed(a) for a in executed), 2),
            "avg_hours_to_decision": _avg([_hours(a.submitted_at, a.decided_at) for a in approved + declined]),
            "avg_hours_to_disbursement": _avg([_hours(a.decided_at, a.executed_at) for a in executed]),
            "in_pipeline": len(in_flight), "delayed": len(delayed_report(db, f)),
            "loans_on_book": len(book), "past_due": past_due,
            "past_due_rate": round(past_due / len(book) * 100, 1) if book else None,
            "outstanding": outstanding_total,
            "par_rate": round(outstanding_pd / outstanding_total * 100, 1) if outstanding_total else None,
            "exceptions_requested": len(exc_rows), "exceptions_approved": exc_by_status.get("APPROVED", 0),
            "exceptions_rejected": exc_by_status.get("REJECTED", 0), "exceptions_pending": exc_by_status.get("PENDING", 0),
        },
        "monthly": [{"month": k, **{kk: round(vv, 2) if isinstance(vv, float) else vv for kk, vv in v.items()}}
                    for k, v in sorted(months.items())],
        "by_product": [{**g, "name": product_names.get(g["key"])} for g in breakdown(lambda a: a.product_code)],
        "by_branch": breakdown(lambda a: a.branch),
        "arrears_buckets": list(buckets.values()),
        "pipeline": [{"status": s, "label": STATUS_LABELS.get(s, s), "count": by_stage[s]}
                     for s in STATUS_LABELS if by_stage.get(s)],
        "performance_sync": sync_state(db),
        "currency": get_setting(db, "institution").get("default_currency"),
    }


# ---------------------------------------------------------------- arrears sync ---

def sync_state(db: Session) -> dict[str, Any]:
    row = db.get(SystemSetting, SYNC_KEY)
    return dict(row.value) if row else {"status": "NEVER"}


def _set_sync(db: Session, **values) -> None:
    row = db.get(SystemSetting, SYNC_KEY)
    if row is None:
        row = SystemSetting(key=SYNC_KEY, value={})
        db.add(row)
    row.value = {**(row.value or {}), **values}


def sync_is_stale(db: Session) -> bool:
    state = sync_state(db)
    if state.get("status") == "RUNNING":
        started = state.get("started_at")
        return bool(started) and datetime.fromisoformat(started) < utcnow() - timedelta(minutes=30)
    finished = state.get("finished_at")
    if not finished:
        return True
    hours = float(get_setting(db, "reporting").get("performance_max_age_hours") or 24)
    return datetime.fromisoformat(finished) < utcnow() - timedelta(hours=hours)


def mark_sync_started(db: Session) -> None:
    _set_sync(db, status="RUNNING", started_at=utcnow().isoformat(), error=None)


def refresh_performance(db: Session, batch_size: int = 200) -> int:
    """Pull the repayment status of every executed loan from core banking."""
    from app.integrations.clients import CoreBankingClient, IntegrationError

    mark_sync_started(db)
    db.commit()
    apps = [a for a in db.scalars(select(LoanApplication).where(LoanApplication.status == "EXECUTED")).unique().all()
            if (a.execution or {}).get("loan_account_number")]
    client = CoreBankingClient(db)
    updated = 0
    try:
        for i in range(0, len(apps), batch_size):
            chunk = apps[i:i + batch_size]
            by_acct = {(a.execution or {})["loan_account_number"]: a for a in chunk}
            items = [{"loan_account_number": acct, "amount": _terms(a).get("amount"),
                      "installment": (a.metrics or {}).get("installment"),
                      "tenor_months": _terms(a).get("tenor_months"),
                      "disbursement_date": (a.execution or {}).get("disbursement_date")} for acct, a in by_acct.items()]
            for s in client.loan_status(items):
                a = by_acct.get(s.get("loan_account_number"))
                if a is None:
                    continue
                p = db.get(LoanPerformance, a.id) or LoanPerformance(application_id=a.id)
                p.loan_account_number = s["loan_account_number"]
                p.status = s.get("status") or ("PAST_DUE" if s.get("days_past_due") else "CURRENT")
                p.days_past_due = int(s.get("days_past_due") or 0)
                p.outstanding_balance = float(s.get("outstanding_balance") or 0)
                p.overdue_amount = float(s.get("overdue_amount") or 0)
                p.installments_overdue = int(s.get("installments_overdue") or 0)
                p.last_payment_date = _date(s.get("last_payment_date"))
                p.next_due_date = _date(s.get("next_due_date"))
                p.as_of = _date(s.get("as_of")) or date.today()
                p.source = client.mode
                db.add(p)
                updated += 1
            db.commit()
    except IntegrationError as exc:
        db.rollback()
        _set_sync(db, status="FAILED", finished_at=utcnow().isoformat(), error=str(exc)[:500])
        db.commit()
        raise
    _set_sync(db, status="COMPLETED", finished_at=utcnow().isoformat(), loans=updated, error=None)
    db.commit()
    return updated


def _date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


# --------------------------------------------------------------------- CSV ---

COLUMNS: dict[str, list[tuple[str, str]]] = {
    "approved": [("reference", "Reference"), ("customer_name", "Customer"), ("national_id", "National ID"),
                 ("product_code", "Product"), ("branch", "Branch"), ("originator", "Originator"), ("analyst", "Analyst"),
                 ("currency", "Currency"), ("requested_amount", "Requested amount"), ("approved_amount", "Approved amount"),
                 ("tenor_months", "Tenor (months)"), ("interest_rate", "Rate %"), ("installment", "Installment"),
                 ("approved_by", "Approved by"), ("approver_role", "Authority"), ("decided_at", "Approved at"),
                 ("exceptions", "Exceptions"), ("conditions", "Conditions"), ("hours_to_decision", "Hours to decision"),
                 ("status_label", "Current status"), ("executed_at", "Disbursed at"),
                 ("disbursed_amount", "Disbursed amount"), ("loan_account_number", "Loan account")],
    "declined": [("reference", "Reference"), ("customer_name", "Customer"), ("national_id", "National ID"),
                 ("product_code", "Product"), ("branch", "Branch"), ("originator", "Originator"), ("analyst", "Analyst"),
                 ("currency", "Currency"), ("requested_amount", "Requested amount"), ("declined_by", "Declined by"),
                 ("approver_role", "Authority"), ("decided_at", "Declined at"), ("reason", "Reason"),
                 ("analyst_recommendation", "Analyst recommendation"), ("ai_recommendation", "AI recommendation"),
                 ("ai_risk_rating", "AI risk rating"), ("policy_breaches", "Hard-limit breaches"),
                 ("hours_to_decision", "Hours to decision")],
    "past-due": [("reference", "Reference"), ("customer_name", "Customer"), ("national_id", "National ID"),
                 ("product_code", "Product"), ("branch", "Branch"), ("originator", "Originator"),
                 ("loan_account_number", "Loan account"), ("currency", "Currency"),
                 ("disbursed_amount", "Disbursed amount"), ("executed_at", "Disbursed at"),
                 ("days_past_due", "Days past due"), ("bucket", "Bucket"), ("installments_overdue", "Installments overdue"),
                 ("overdue_amount", "Overdue amount"), ("outstanding_balance", "Outstanding"),
                 ("last_payment_date", "Last payment"), ("exceptions", "Exceptions at approval"), ("as_of", "As of")],
    "delayed": [("reference", "Reference"), ("customer_name", "Customer"), ("product_code", "Product"),
                ("branch", "Branch"), ("currency", "Currency"), ("requested_amount", "Requested amount"),
                ("stage", "Stage"), ("owner", "With"), ("stage_entered_at", "In stage since"),
                ("hours_in_stage", "Hours in stage"), ("sla_hours", "SLA hours"), ("hours_over_sla", "Hours over SLA"),
                ("return_count", "Returns")],
    "exceptions": [("reference", "Reference"), ("customer_name", "Customer"), ("product_code", "Product"),
                   ("branch", "Branch"), ("title", "Exception"), ("category", "Category"), ("rule_code", "Rule"),
                   ("policy_requirement", "Policy"), ("actual_value", "Actual"), ("exception_status", "Status"),
                   ("requested_by", "Requested by"), ("requested_at", "Requested at"), ("justification", "Justification"),
                   ("decided_by", "Decided by"), ("decided_at", "Decided at"), ("decision_notes", "Decision notes"),
                   ("hours_to_decision", "Hours to decision")],
}


def to_csv(report: str, rows: list[dict[str, Any]]) -> bytes:
    cols = COLUMNS[report]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([h for _, h in cols])
    for r in rows:
        out = []
        for key, _ in cols:
            v = r.get(key)
            if isinstance(v, datetime):
                v = v.strftime("%Y-%m-%d %H:%M")
            elif isinstance(v, date):
                v = v.isoformat()
            elif isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
                v = "'" + v  # neutralise spreadsheet formula injection
            out.append("" if v is None else v)
        writer.writerow(out)
    return ("﻿" + buf.getvalue()).encode("utf-8")
