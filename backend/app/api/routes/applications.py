from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, get_current_user
from app.api.serializers import (application_summary, contract_out, document_out, product_snapshot, user_brief)
from app.core.database import get_db, utcnow
from app.core.security import BACK_OFFICE_ROLES, CREDIT_ROLES, ORIGINATOR_ROLES, Role
from app.models import AgentRun, ApplicationDocument, GeneratedContract, LoanApplication, Product, User
from app.services import workflow
from app.services.exceptions import authority_role
from app.services.audit import audit
from app.services.calculators import amortization_schedule
from app.services.policy_engine import build_context, current_terms, document_checklist, evaluate_rules
from app.services.settings_service import get_setting
from app.services.storage import (StorageError, get_storage, guess_type, make_key, sha256, validate_upload)
from app.services.text_extract import extract_text
from app.worker import dispatch

router = APIRouter(tags=["applications"])

EDITABLE = {"DRAFT", "RETURNED_FOR_INFO"}


def _load(db: Session, app_id: int, user: User) -> LoanApplication:
    app = db.get(LoanApplication, app_id)
    if app is None:
        raise HTTPException(404, "Application not found")
    if not workflow.can_view(app, user):
        raise HTTPException(403, "You do not have access to this application")
    return app


def _sync_columns(app: LoanApplication, data: dict[str, Any]) -> None:
    c, loan = data.get("customer") or {}, data.get("loan") or {}
    app.customer_name = (c.get("full_name") or "").strip() or "(unnamed)"
    app.national_id = c.get("national_id")
    app.cif = c.get("cif")
    app.requested_amount = float(loan.get("amount") or 0)
    app.tenor_months = int(loan.get("tenor_months") or 0)


def _detail(db: Session, app: LoanApplication, user: User) -> dict[str, Any]:
    cfg = (app.product_snapshot or {}).get("config") or {}
    ctx = build_context(app, get_setting(db, "institution"))
    uploaded = {d.doc_type for d in app.documents}
    sla = get_setting(db, "workflow").get("sla_hours", {}).get(app.status)
    return {
        **application_summary(app, workflow.overdue(db, app)),
        "channel": app.channel, "data": app.data, "product_snapshot": app.product_snapshot,
        "metrics": ctx["metrics"] if app.status in EDITABLE else (app.metrics or ctx["metrics"]),
        "rule_results": app.rule_results if app.rule_results else evaluate_rules(ctx, cfg),
        "document_checklist": document_checklist(ctx, cfg, uploaded),
        "ai_overview": app.ai_overview, "analyst_review": app.analyst_review, "approval": app.approval,
        "approver_role": app.approver_role, "contracts_status": app.contracts_status,
        "qc_status": app.qc_status, "qc_review": app.qc_review, "execution": app.execution,
        "return_notes": app.return_notes, "return_count": app.return_count,
        "documents": [document_out(d) for d in app.documents],
        "contracts": [contract_out(c) for c in app.contracts],
        "events": [{"id": e.id, "action": e.action, "from_status": e.from_status, "to_status": e.to_status,
                    "actor_name": e.actor_name, "actor_role": e.actor_role, "notes": e.notes, "payload": e.payload,
                    "created_at": e.created_at} for e in app.events],
        "available_actions": workflow.available_actions(app, user, get_setting(db, "workflow")),
        "is_originator": workflow.is_originator_of(app, user),
        "is_assigned_analyst": app.assigned_analyst_id == user.id,
        "sla_hours": sla, "decided_at": app.decided_at, "executed_at": app.executed_at,
        "current_terms": current_terms(app),
        **_study_extras(db, app, user),
    }


def _study_extras(db: Session, app: LoanApplication, user: User) -> dict[str, Any]:
    from app.api.routes.credit_study import study_extras

    return study_extras(db, app, user)


# ---------------------------------------------------------------- listing ---

@router.get("/applications")
def list_applications(scope: str = "queue", status: str | None = None, product_code: str | None = None,
                      q: str | None = None, page: int = 1, page_size: int = 25, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    stmt = select(LoanApplication)
    if scope == "queue":
        stmt = stmt.where(workflow.queue_filter(user, authority_role(db)))
    elif scope == "mine":
        stmt = stmt.where(LoanApplication.created_by_id == user.id)
    elif not user.has_role(Role.ADMIN, Role.AUDITOR, *CREDIT_ROLES, *BACK_OFFICE_ROLES):
        # originators: own and branch applications
        conds = [LoanApplication.created_by_id == user.id]
        if user.branch:
            conds.append(LoanApplication.branch == user.branch)
        stmt = stmt.where(or_(*conds))
    if status:
        stmt = stmt.where(LoanApplication.status.in_(status.split(",")))
    if product_code:
        stmt = stmt.where(LoanApplication.product_code == product_code)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(LoanApplication.reference.ilike(like), LoanApplication.customer_name.ilike(like),
                              LoanApplication.national_id.ilike(like), LoanApplication.cif.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    page_size = max(1, min(page_size, 200))
    rows = db.scalars(stmt.order_by(LoanApplication.updated_at.desc()).offset((max(page, 1) - 1) * page_size)
                      .limit(page_size)).all()
    return {"total": total, "items": [application_summary(a, workflow.overdue(db, a)) for a in rows]}


class CalcIn(BaseModel):
    product_id: int
    data: dict[str, Any]
    terms: dict[str, Any] | None = None


@router.post("/applications/calculate")
def calculate(body: CalcIn, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    from app.services.samples import sample_application

    product = db.get(Product, body.product_id)
    if not product:
        raise HTTPException(404, "Product not found")
    app = sample_application(product)
    app.data, app.approval, app.currency = body.data, None, product.currency
    ctx = build_context(app, get_setting(db, "institution"), body.terms)
    return {"metrics": ctx["metrics"], "rules": evaluate_rules(ctx, product.config)}


# ------------------------------------------------------------ create/edit ---

class ApplicationIn(BaseModel):
    product_id: int
    channel: str = "BRANCH"
    data: dict[str, Any] = Field(default_factory=dict)


class ApplicationUpdate(BaseModel):
    data: dict[str, Any]
    product_id: int | None = None


@router.post("/applications", status_code=201)
def create_application(body: ApplicationIn, request: Request, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    if not user.has_role(*ORIGINATOR_ROLES):
        raise HTTPException(403, "Only Relationship Managers, Customer Care and Sales officers can originate loans")
    product = db.get(Product, body.product_id)
    if not product or product.status != "ACTIVE":
        raise HTTPException(400, "Select an active product")
    prefix = get_setting(db, "workflow").get("reference_prefix", "LN")
    app = LoanApplication(reference=f"TMP-{uuid.uuid4().hex[:12]}", status="DRAFT", product_id=product.id,
                          product_code=product.code, product_version=product.version,
                          product_snapshot=product_snapshot(product), currency=product.currency,
                          branch=user.branch, channel=body.channel, data=body.data, created_by_id=user.id,
                          stage_entered_at=utcnow(), customer_name="")
    _sync_columns(app, body.data)
    db.add(app)
    db.flush()
    app.reference = f"{prefix}-{utcnow().year}-{app.id:06d}"
    workflow._event(db, app, "create", None, "DRAFT", user)
    audit(db, user, "application.created", "application", app.id, {"reference": app.reference}, client_ip(request))
    db.commit()
    db.refresh(app)
    return _detail(db, app, user)


@router.get("/applications/{app_id}")
def get_application(app_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _detail(db, _load(db, app_id, user), user)


@router.put("/applications/{app_id}")
def update_application(app_id: int, body: ApplicationUpdate, request: Request, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    if app.status not in EDITABLE or not workflow.is_originator_of(app, user):
        raise HTTPException(409, "The application can only be edited by its originator while in draft or returned")
    if body.product_id and body.product_id != app.product_id:
        product = db.get(Product, body.product_id)
        if not product or product.status != "ACTIVE":
            raise HTTPException(400, "Select an active product")
        app.product_id, app.product_code, app.currency = product.id, product.code, product.currency
    product = db.get(Product, app.product_id)
    if product and product.status == "ACTIVE":  # pick up the latest product version until submission
        app.product_snapshot, app.product_version = product_snapshot(product), product.version
    app.data = body.data
    _sync_columns(app, body.data)
    audit(db, user, "application.updated", "application", app.id, None, client_ip(request))
    db.commit()
    db.refresh(app)
    return _detail(db, app, user)


class ActionIn(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)


@router.post("/applications/{app_id}/actions/{action}")
def act(app_id: int, action: str, body: ActionIn, request: Request, db: Session = Depends(get_db),
        user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    try:
        jobs = workflow.perform(db, app, action, user, body.payload, client_ip(request))
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(403, str(exc)) from exc
    except workflow.WorkflowError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    for job, arg in jobs:
        dispatch(job, arg)
    db.expire_all()
    return _detail(db, db.get(LoanApplication, app_id), user)


class AnalysisDraft(BaseModel):
    review: dict[str, Any]


@router.put("/applications/{app_id}/analysis-draft")
def save_analysis_draft(app_id: int, body: AnalysisDraft, db: Session = Depends(get_db),
                        user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    if app.status != "UNDER_ANALYSIS" or app.assigned_analyst_id != user.id:
        raise HTTPException(403, "Only the assigned analyst can save the analysis")
    app.analyst_review = {**body.review, "draft": True, "saved_at": utcnow().isoformat()}
    db.commit()
    return {"ok": True}


@router.post("/applications/{app_id}/rerun/{agent}")
def rerun_agent(app_id: int, agent: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    if agent == "credit_overview":
        if app.status not in ("PENDING_ASSIGNMENT", "UNDER_ANALYSIS") or not user.has_role(
                Role.HEAD_OF_CREDIT, Role.CREDIT_ANALYST):
            raise HTTPException(403, "The overview can be refreshed by credit staff before the recommendation")
        app.ai_overview_status = "PENDING"
        job = "credit_overview_only"
    elif agent == "contracts":
        if app.status not in ("CONTRACT_PREPARATION", "QC_RETURNED") or not workflow.is_originator_of(app, user):
            raise HTTPException(403, "Contracts can be regenerated by the originator before QC")
        app.contracts_status = "PENDING"
        job = "contracts"
    elif agent == "qc":
        if app.status != "PENDING_QC" or not user.has_role(Role.CREDIT_QC):
            raise HTTPException(403, "Only Credit QC can re-run the QC pre-check")
        app.qc_status = "PENDING"
        job = "qc_precheck"
    else:
        raise HTTPException(404, "Unknown agent")
    workflow._event(db, app, f"rerun_{agent}", app.status, app.status, user)
    db.commit()
    dispatch(job, app.id)
    db.expire_all()
    return _detail(db, db.get(LoanApplication, app_id), user)


@router.get("/applications/{app_id}/agent-runs")
def agent_runs(app_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _load(db, app_id, user)
    rows = db.scalars(select(AgentRun).where(AgentRun.application_id == app_id).order_by(AgentRun.id.desc())).all()
    return [{"id": r.id, "agent": r.agent, "status": r.status, "mode": r.mode, "provider": r.provider,
             "model": r.model, "input_tokens": r.input_tokens, "output_tokens": r.output_tokens, "error": r.error,
             "trace": r.trace, "started_at": r.started_at, "finished_at": r.finished_at} for r in rows]


@router.get("/applications/{app_id}/schedule")
def schedule(app_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    m = build_context(app, get_setting(db, "institution"))["metrics"]
    return {"metrics": m, "rows": amortization_schedule(m["amount"], m["interest_rate"], m["tenor_months"])}


# --------------------------------------------------------------- documents ---

def _can_upload(app: LoanApplication, user: User) -> bool:
    if app.status in workflow.FINAL_STATUSES or user.has_role(Role.AUDITOR) and len(user.roles) == 1:
        return False
    return workflow.is_originator_of(app, user) or user.has_role(*CREDIT_ROLES, *BACK_OFFICE_ROLES)


def _store_document(db: Session, app: LoanApplication, user: User, filename: str, data: bytes, doc_type: str,
                    category: str, allowed: set[str] | None = None) -> ApplicationDocument:
    try:
        validate_upload(filename, data, allowed)
    except StorageError as exc:
        raise HTTPException(400, str(exc)) from exc
    key = make_key(f"applications/{app.id}/documents", filename)
    get_storage(db).put(key, data, guess_type(filename))
    doc = ApplicationDocument(application_id=app.id, doc_type=doc_type, category=category, filename=filename,
                              storage_key=key, mime_type=guess_type(filename), size_bytes=len(data), sha256=sha256(data),
                              extracted_text=extract_text(filename, data, 60_000) or None, uploaded_by_id=user.id,
                              uploaded_by_name=user.full_name)
    db.add(doc)
    db.flush()
    return doc


@router.post("/applications/{app_id}/documents", status_code=201)
async def upload_document(app_id: int, request: Request, doc_type: str = Form(...), category: str = Form("SUPPORTING"),
                          file: UploadFile = File(...), db: Session = Depends(get_db),
                          user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    if not _can_upload(app, user):
        raise HTTPException(403, "You cannot upload documents to this application at its current stage")
    if category not in ("SUPPORTING", "QC", "OPERATIONS", "CREDIT"):
        raise HTTPException(400, "Invalid document category")
    data = await file.read()
    doc = _store_document(db, app, user, file.filename or "document", data, doc_type.strip().upper()[:60], category)
    audit(db, user, "document.uploaded", "application", app.id, {"document_id": doc.id, "type": doc.doc_type},
          client_ip(request))
    db.commit()
    return document_out(doc)


@router.get("/applications/{app_id}/documents/{doc_id}/download")
def download_document(app_id: int, doc_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _load(db, app_id, user)
    doc = db.get(ApplicationDocument, doc_id)
    if not doc or doc.application_id != app_id:
        raise HTTPException(404, "Document not found")
    data = get_storage(db).get(doc.storage_key)
    return Response(data, media_type=doc.mime_type or "application/octet-stream",
                    headers={"Content-Disposition": f'inline; filename="{doc.filename}"'})


@router.delete("/applications/{app_id}/documents/{doc_id}")
def delete_document(app_id: int, doc_id: int, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    doc = db.get(ApplicationDocument, doc_id)
    if not doc or doc.application_id != app_id:
        raise HTTPException(404, "Document not found")
    if doc.uploaded_by_id != user.id or app.status in workflow.FINAL_STATUSES:
        raise HTTPException(403, "Only the uploader can remove a document before the file is closed")
    if db.scalar(select(GeneratedContract).where(GeneratedContract.signed_document_id == doc.id)):
        raise HTTPException(409, "This document is the signed copy of a contract; upload a replacement instead")
    db.delete(doc)
    audit(db, user, "document.deleted", "application", app.id, {"document_id": doc_id}, client_ip(request))
    db.commit()
    return {"ok": True}


# --------------------------------------------------------------- contracts ---

@router.get("/applications/{app_id}/contracts/{contract_id}/download")
def download_contract(app_id: int, contract_id: int, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    _load(db, app_id, user)
    c = db.get(GeneratedContract, contract_id)
    if not c or c.application_id != app_id:
        raise HTTPException(404, "Contract not found")
    return Response(get_storage(db).get(c.storage_key), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{c.filename}"'})


@router.post("/applications/{app_id}/contracts/{contract_id}/signed", status_code=201)
async def upload_signed_contract(app_id: int, contract_id: int, request: Request, file: UploadFile = File(...),
                                 db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    if app.status not in ("CONTRACT_PREPARATION", "QC_RETURNED") or not workflow.is_originator_of(app, user):
        raise HTTPException(403, "Signed contracts are uploaded by the originator during contract preparation")
    c = db.get(GeneratedContract, contract_id)
    if not c or c.application_id != app_id or c.status == "SUPERSEDED":
        raise HTTPException(404, "Contract not found")
    data = await file.read()
    doc = _store_document(db, app, user, file.filename or f"signed_{c.filename}", data, f"SIGNED_{c.template_code}"[:60],
                          "SIGNED_CONTRACT")
    c.signed_document_id, c.status = doc.id, "SIGNED_UPLOADED"
    audit(db, user, "contract.signed_uploaded", "application", app.id, {"contract_id": c.id, "document_id": doc.id},
          client_ip(request))
    db.commit()
    return contract_out(c)


# ---------------------------------------------------------------------- QC ---

class QcItemUpdate(BaseModel):
    item_id: str
    officer_status: str | None = Field(default=None, pattern="^(PASS|FAIL|WAIVED)$")
    officer_note: str | None = None


@router.put("/applications/{app_id}/qc/items")
def update_qc_item(app_id: int, body: QcItemUpdate, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    if app.status != "PENDING_QC" or not user.has_role(Role.CREDIT_QC):
        raise HTTPException(403, "Only Credit QC can update the checklist while the file is pending QC")
    review = dict(app.qc_review or {})
    items = [dict(i) for i in review.get("items", [])]
    item = next((i for i in items if i["id"] == body.item_id), None)
    if not item:
        raise HTTPException(404, "Checklist item not found")
    if body.officer_status == "WAIVED" and not (body.officer_note or "").strip():
        raise HTTPException(400, "A justification is required to waive an item")
    item.update(officer_status=body.officer_status, officer_note=(body.officer_note or "").strip() or None,
                resolved_by=user.full_name, resolved_at=utcnow().isoformat())
    review["items"] = items
    app.qc_review = review
    audit(db, user, "qc.item_updated", "application", app.id, body.model_dump(), client_ip(request))
    db.commit()
    return review


@router.get("/applications/{app_id}/team")
def team(app_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    app = _load(db, app_id, user)
    return {"originator": user_brief(app.created_by), "analyst": user_brief(app.assigned_analyst),
            "approver_role": app.approver_role}
