"""Credit study extras: policy exception requests (decided by the CCO) and embedded e-mail correspondence."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import client_ip, get_current_user
from app.api.routes.applications import _load, _store_document
from app.core.database import get_db
from app.core.security import ROLE_LABELS
from app.models import ApplicationDocument, ApplicationEmail, CreditException, LoanApplication, User
from app.services import exceptions as exc_svc
from app.services import workflow
from app.services.audit import audit, notify_role, notify_users
from app.services.email_import import EmailParseError, parse_email_file, render_text, tidy
from app.services.storage import ALLOWED_UPLOAD_EXT, StorageError, validate_upload

router = APIRouter(tags=["credit study"])


def email_out(m: ApplicationEmail) -> dict[str, Any]:
    return {"id": m.id, "source": m.source, "subject": m.subject, "sender": m.sender, "recipients": m.recipients,
            "cc": m.cc, "sent_at": m.sent_at, "body_text": m.body_text, "analyst_note": m.analyst_note,
            "include_in_study": m.include_in_study, "document_id": m.document_id, "attachments": m.attachments or [],
            "added_by_name": m.added_by_name, "created_at": m.created_at}


def study_extras(db: Session, app: LoanApplication, user: User) -> dict[str, Any]:
    role = exc_svc.authority_role(db)
    return {
        "exceptions": [exc_svc.exception_out(e) for e in app.exceptions],
        "emails": [email_out(m) for m in app.emails],
        "exception_authority": {"role": role, "label": ROLE_LABELS.get(role, role.replace("_", " ").title())},
        "can_decide_exceptions": user.has_role(role) and app.status in ("UNDER_ANALYSIS", "PENDING_APPROVAL"),
        "can_edit_study": app.status == "UNDER_ANALYSIS" and app.assigned_analyst_id == user.id,
    }


def _event(db: Session, app: LoanApplication, user: User, action: str, notes: str | None, payload: dict) -> None:
    workflow._event(db, app, action, app.status, app.status, user, notes, payload)


# -------------------------------------------------------------- exceptions ---

class ExceptionIn(BaseModel):
    title: str = ""
    category: str = "POLICY"
    rule_code: str | None = None
    severity: str | None = None
    policy_requirement: str | None = None
    actual_value: str | None = None
    justification: str = ""
    mitigants: str | None = None
    supporting_email_ids: list[int] = Field(default_factory=list)


class ExceptionUpdate(BaseModel):
    title: str | None = None
    justification: str | None = None
    mitigants: str | None = None
    supporting_email_ids: list[int] | None = None


class DecisionIn(BaseModel):
    decision: str
    notes: str | None = None
    conditions: list[str] = Field(default_factory=list)


def _get_exception(app: LoanApplication, exc_id: int) -> CreditException:
    exc = next((e for e in app.exceptions if e.id == exc_id), None)
    if exc is None:
        raise HTTPException(404, "Exception not found")
    return exc


def _guard(fn, *args):
    try:
        return fn(*args)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except exc_svc.ExceptionError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/applications/{app_id}/exceptions")
def list_exceptions(app_id: int, amount: float | None = None, tenor_months: int | None = None,
                    interest_rate: float | None = None, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    from app.services.policy_engine import build_context, evaluate_rules
    from app.services.settings_service import get_setting

    app = _load(db, app_id, user)
    terms = None
    if amount or tenor_months or interest_rate is not None:
        terms = workflow._terms({"amount": amount, "tenor_months": tenor_months, "interest_rate": interest_rate}, app)
    ctx = build_context(app, get_setting(db, "institution"), terms)
    rules = evaluate_rules(ctx, (app.product_snapshot or {}).get("config") or {})
    return {**study_extras(db, app, user), "suggestions": exc_svc.suggestions(app, rules)}


@router.post("/applications/{app_id}/exceptions", status_code=201)
def request_exception(app_id: int, body: ExceptionIn, request: Request, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    exc = _guard(exc_svc.request_exception, db, app, user, body.model_dump())
    _event(db, app, user, "exception_requested", exc.title, {"exception_id": exc.id, "rule_code": exc.rule_code})
    audit(db, user, "exception.requested", "application", app.id, {"exception_id": exc.id, "title": exc.title},
          client_ip(request))
    notify_role(db, exc_svc.authority_role(db), f"Exception requested on {app.reference}",
                f"{user.full_name}: {exc.title}", f"/applications/{app.id}")
    db.commit()
    return exc_svc.exception_out(exc)


@router.put("/applications/{app_id}/exceptions/{exc_id}")
def update_exception(app_id: int, exc_id: int, body: ExceptionUpdate, request: Request, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    exc = _get_exception(app, exc_id)
    _guard(exc_svc.update_exception, app, exc, user, body.model_dump(exclude_unset=True))
    audit(db, user, "exception.updated", "application", app.id, {"exception_id": exc.id}, client_ip(request))
    db.commit()
    return exc_svc.exception_out(exc)


@router.post("/applications/{app_id}/exceptions/{exc_id}/withdraw")
def withdraw_exception(app_id: int, exc_id: int, request: Request, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    exc = _get_exception(app, exc_id)
    _guard(exc_svc.withdraw_exception, app, exc, user)
    _event(db, app, user, "exception_withdrawn", exc.title, {"exception_id": exc.id})
    audit(db, user, "exception.withdrawn", "application", app.id, {"exception_id": exc.id}, client_ip(request))
    db.commit()
    return exc_svc.exception_out(exc)


@router.post("/applications/{app_id}/exceptions/{exc_id}/decision")
def decide_exception(app_id: int, exc_id: int, body: DecisionIn, request: Request, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    exc = _get_exception(app, exc_id)
    _guard(exc_svc.decide_exception, db, app, exc, user, body.decision, body.notes, body.conditions)
    verb = "approved" if exc.status == "APPROVED" else "rejected"
    _event(db, app, user, f"exception_{verb}", f"{exc.title}" + (f" - {exc.decision_notes}" if exc.decision_notes else ""),
           {"exception_id": exc.id, "conditions": exc.decision_conditions})
    audit(db, user, f"exception.{verb}", "application", app.id, {"exception_id": exc.id}, client_ip(request))
    notify_users(db, [app.assigned_analyst], f"Exception {verb} on {app.reference}",
                 f"{exc.title}" + (f": {exc.decision_notes}" if exc.decision_notes else ""), f"/applications/{app.id}")
    db.commit()
    return exc_svc.exception_out(exc)


# ----------------------------------------------------------------- e-mails ---

def _require_analyst(app: LoanApplication, user: User) -> None:
    if app.status != "UNDER_ANALYSIS" or app.assigned_analyst_id != user.id:
        raise HTTPException(403, "Only the assigned analyst can change the correspondence while the application is "
                                 "under analysis")


@router.post("/applications/{app_id}/emails/upload", status_code=201)
async def upload_email(app_id: int, request: Request, file: UploadFile = File(...), analyst_note: str = Form(""),
                       db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    _require_analyst(app, user)
    data = await file.read()
    filename = file.filename or "message.eml"
    try:
        validate_upload(filename, data, {".eml", ".msg"})
        parsed = parse_email_file(filename, data)
    except (StorageError, EmailParseError) as exc:
        raise HTTPException(400, str(exc)) from exc
    original = _store_document(db, app, user, filename, data, "EMAIL", "CORRESPONDENCE", {".eml", ".msg"})
    original.extracted_text = render_text(parsed.subject, parsed.sender, parsed.recipients, parsed.cc,
                                          parsed.sent_at, parsed.body_text)
    attachments = []
    for name, payload in parsed.attachments:
        try:
            validate_upload(name, payload, ALLOWED_UPLOAD_EXT)
        except StorageError as exc:
            attachments.append({"filename": name, "document_id": None, "size_bytes": len(payload), "skipped": str(exc)})
            continue
        doc = _store_document(db, app, user, name, payload, "EMAIL_ATTACHMENT", "CORRESPONDENCE")
        attachments.append({"filename": name, "document_id": doc.id, "size_bytes": len(payload)})
    attachments += [{"filename": n, "document_id": None, "size_bytes": 0, "skipped": "Embedded item not extracted"}
                    for n in parsed.skipped]
    msg = ApplicationEmail(application_id=app.id, source=filename.rsplit(".", 1)[-1].upper(),
                           subject=parsed.subject[:500] or "(no subject)", sender=parsed.sender, recipients=parsed.recipients,
                           cc=parsed.cc, sent_at=parsed.sent_at, body_text=parsed.body_text,
                           analyst_note=analyst_note.strip() or None, include_in_study=True, document_id=original.id,
                           attachments=attachments, added_by_id=user.id, added_by_name=user.full_name)
    db.add(msg)
    app.emails.append(msg)
    db.flush()
    _event(db, app, user, "email_embedded", msg.subject, {"email_id": msg.id})
    audit(db, user, "email.embedded", "application", app.id, {"email_id": msg.id, "source": msg.source},
          client_ip(request))
    db.commit()
    return email_out(msg)


class EmailIn(BaseModel):
    subject: str
    sender: str | None = None
    recipients: str | None = None
    cc: str | None = None
    sent_at: datetime | None = None
    body_text: str
    analyst_note: str | None = None


@router.post("/applications/{app_id}/emails", status_code=201)
def add_email(app_id: int, body: EmailIn, request: Request, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    _require_analyst(app, user)
    text = tidy(body.body_text)
    if not body.subject.strip() or not text:
        raise HTTPException(400, "Enter at least the subject and the message text")
    msg = ApplicationEmail(application_id=app.id, source="PASTED", subject=body.subject.strip()[:500],
                           sender=(body.sender or "").strip() or None, recipients=(body.recipients or "").strip() or None,
                           cc=(body.cc or "").strip() or None, sent_at=body.sent_at, body_text=text,
                           analyst_note=(body.analyst_note or "").strip() or None, include_in_study=True,
                           attachments=[], added_by_id=user.id, added_by_name=user.full_name)
    db.add(msg)
    app.emails.append(msg)
    db.flush()
    _event(db, app, user, "email_embedded", msg.subject, {"email_id": msg.id})
    audit(db, user, "email.embedded", "application", app.id, {"email_id": msg.id, "source": "PASTED"},
          client_ip(request))
    db.commit()
    return email_out(msg)


class EmailUpdate(BaseModel):
    analyst_note: str | None = None
    include_in_study: bool | None = None


def _get_email(app: LoanApplication, email_id: int) -> ApplicationEmail:
    msg = next((m for m in app.emails if m.id == email_id), None)
    if msg is None:
        raise HTTPException(404, "E-mail not found")
    return msg


@router.put("/applications/{app_id}/emails/{email_id}")
def update_email(app_id: int, email_id: int, body: EmailUpdate, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    _require_analyst(app, user)
    msg = _get_email(app, email_id)
    if body.analyst_note is not None:
        msg.analyst_note = body.analyst_note.strip() or None
    if body.include_in_study is not None:
        msg.include_in_study = body.include_in_study
    db.commit()
    return email_out(msg)


@router.delete("/applications/{app_id}/emails/{email_id}")
def delete_email(app_id: int, email_id: int, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    _require_analyst(app, user)
    msg = _get_email(app, email_id)
    if any(email_id in (e.supporting_email_ids or []) for e in app.exceptions if e.status in exc_svc.OPEN):
        raise HTTPException(409, "This e-mail supports an exception request. Remove it from the exception first.")
    doc_ids = [msg.document_id] + [a.get("document_id") for a in msg.attachments or []]
    app.emails.remove(msg)
    db.delete(msg)
    for doc_id in filter(None, doc_ids):
        doc = db.get(ApplicationDocument, doc_id)
        if doc is not None and doc.application_id == app.id:
            db.delete(doc)
    _event(db, app, user, "email_removed", msg.subject, {"email_id": email_id})
    audit(db, user, "email.removed", "application", app.id, {"email_id": email_id}, client_ip(request))
    db.commit()
    return {"ok": True}
