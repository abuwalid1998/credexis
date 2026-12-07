"""Contract templates & credit policy knowledge base."""
from __future__ import annotations

import json
from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import rag
from app.ai.agents import ask_policy
from app.api.deps import client_ip, get_current_user, require_roles
from app.api.serializers import knowledge_out, template_out
from app.core.database import get_db
from app.core.expressions import ExpressionError, compile_expression
from app.core.security import Role
from app.models import ContractTemplate, KnowledgeChunk, KnowledgeDocument, Product, User
from app.services import contract_engine
from app.services.audit import audit
from app.services.policy_engine import build_context
from app.services.samples import sample_application
from app.services.settings_service import get_setting
from app.services.storage import StorageError, get_storage, guess_type, make_key, validate_upload
from app.worker import dispatch

router = APIRouter()
TEMPLATE_ADMINS = (Role.ADMIN, Role.HEAD_OF_CREDIT)
KB_ADMINS = (Role.ADMIN, Role.HEAD_OF_CREDIT)


# ------------------------------------------------------ contract templates ---

@router.get("/contract-templates", tags=["contracts"])
def list_templates(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return [template_out(t) for t in db.scalars(select(ContractTemplate).order_by(ContractTemplate.name)).all()]


@router.post("/contract-templates", tags=["contracts"], status_code=201)
async def upload_template(request: Request, code: str = Form(...), name: str = Form(...),
                          description: str = Form(""), language: str = Form("en"),
                          requires_signature: bool = Form(True), file: UploadFile = File(...),
                          db: Session = Depends(get_db), user: User = Depends(require_roles(*TEMPLATE_ADMINS))):
    code = code.strip().upper()
    if db.scalar(select(ContractTemplate).where(ContractTemplate.code == code)):
        raise HTTPException(409, "Template code already exists - upload a new version from the template page")
    data = await file.read()
    try:
        validate_upload(file.filename or "", data, {".pdf"})
        fields = contract_engine.discover_fields(data)
    except StorageError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"Could not read PDF form: {exc}") from exc
    if not fields:
        raise HTTPException(400, "The PDF has no fillable form fields. Add AcroForm fields in your PDF editor.")
    key = make_key("templates", file.filename or f"{code}.pdf")
    get_storage(db).put(key, data, "application/pdf")
    tpl = ContractTemplate(code=code, name=name, description=description or None, language=language,
                           filename=file.filename or f"{code}.pdf", storage_key=key, fields=fields, field_mappings={},
                           requires_signature=requires_signature, created_by_id=user.id)
    db.add(tpl)
    db.flush()
    audit(db, user, "template.created", "contract_template", tpl.id, {"code": code, "fields": len(fields)},
          client_ip(request))
    db.commit()
    return template_out(tpl)


@router.post("/contract-templates/{tpl_id}/version", tags=["contracts"])
async def upload_template_version(tpl_id: int, request: Request, file: UploadFile = File(...),
                                  db: Session = Depends(get_db), user: User = Depends(require_roles(*TEMPLATE_ADMINS))):
    tpl = db.get(ContractTemplate, tpl_id)
    if not tpl:
        raise HTTPException(404, "Template not found")
    data = await file.read()
    try:
        validate_upload(file.filename or "", data, {".pdf"})
        fields = contract_engine.discover_fields(data)
    except (StorageError, Exception) as exc:  # noqa: BLE001
        raise HTTPException(400, str(exc)) from exc
    key = make_key("templates", file.filename or f"{tpl.code}.pdf")
    get_storage(db).put(key, data, "application/pdf")
    names = {f["name"] for f in fields}
    tpl.storage_key, tpl.filename, tpl.fields = key, file.filename or tpl.filename, fields
    tpl.field_mappings = {k: v for k, v in (tpl.field_mappings or {}).items() if k in names}
    tpl.version += 1
    audit(db, user, "template.new_version", "contract_template", tpl.id, {"version": tpl.version}, client_ip(request))
    db.commit()
    return template_out(tpl)


class TemplateUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    language: str | None = None
    field_mappings: dict[str, str] | None = None
    requires_signature: bool | None = None
    flatten_output: bool | None = None
    is_active: bool | None = None


@router.put("/contract-templates/{tpl_id}", tags=["contracts"])
def update_template(tpl_id: int, body: TemplateUpdate, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_roles(*TEMPLATE_ADMINS))):
    tpl = db.get(ContractTemplate, tpl_id)
    if not tpl:
        raise HTTPException(404, "Template not found")
    changes = body.model_dump(exclude_unset=True)
    if "field_mappings" in changes:
        names = {f["name"] for f in tpl.fields or []}
        clean = {}
        for field, expr in (changes["field_mappings"] or {}).items():
            if field not in names or not (expr or "").strip():
                continue
            try:
                compile_expression(expr)
            except ExpressionError as exc:
                raise HTTPException(400, f"Field '{field}': {exc}") from exc
            clean[field] = expr.strip()
        changes["field_mappings"] = clean
    for k, v in changes.items():
        setattr(tpl, k, v)
    audit(db, user, "template.updated", "contract_template", tpl.id, {"fields": list(changes)}, client_ip(request))
    db.commit()
    return template_out(tpl)


@router.get("/contract-templates/{tpl_id}/download", tags=["contracts"])
def download_template(tpl_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    tpl = db.get(ContractTemplate, tpl_id)
    if not tpl:
        raise HTTPException(404, "Template not found")
    return Response(get_storage(db).get(tpl.storage_key), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{tpl.filename}"'})


@router.post("/contract-templates/{tpl_id}/preview", tags=["contracts"])
def preview_template(tpl_id: int, product_id: int | None = None, db: Session = Depends(get_db),
                     _: User = Depends(get_current_user)):
    """Fill the template with sample data; returns resolution report (and PDF via ?format=pdf)."""
    tpl = db.get(ContractTemplate, tpl_id)
    if not tpl:
        raise HTTPException(404, "Template not found")
    ctx = build_context(sample_application(db.get(Product, product_id) if product_id else None),
                        get_setting(db, "institution"))
    values, unfilled, errors = contract_engine.resolve_values(tpl, ctx)
    return {"values": values, "unfilled": unfilled, "errors": errors}


@router.get("/contract-templates/{tpl_id}/preview.pdf", tags=["contracts"])
def preview_pdf(tpl_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    tpl = db.get(ContractTemplate, tpl_id)
    if not tpl:
        raise HTTPException(404, "Template not found")
    ctx = build_context(sample_application(), get_setting(db, "institution"))
    values, _, _ = contract_engine.resolve_values(tpl, ctx)
    pdf = contract_engine.fill_pdf(get_storage(db).get(tpl.storage_key), values, tpl.flatten_output)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="preview_{tpl.filename}"'})


# ----------------------------------------------------------- knowledge base ---

@router.get("/knowledge", tags=["knowledge"])
def list_knowledge(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return [knowledge_out(k) for k in db.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.id.desc())).all()]


@router.post("/knowledge", tags=["knowledge"], status_code=201)
async def upload_knowledge(request: Request, title: str = Form(...), description: str = Form(""),
                           doc_type: str = Form("CREDIT_POLICY"), scope: str = Form("GLOBAL"),
                           product_codes: str = Form("[]"), version_label: str = Form(""),
                           effective_date: str = Form(""), file: UploadFile = File(...),
                           db: Session = Depends(get_db), user: User = Depends(require_roles(*KB_ADMINS))):
    data = await file.read()
    try:
        validate_upload(file.filename or "", data, {".pdf", ".docx", ".txt", ".md"})
        codes = [str(c).upper() for c in json.loads(product_codes or "[]")]
        eff = date.fromisoformat(effective_date) if effective_date else None
    except (StorageError, ValueError) as exc:
        raise HTTPException(400, str(exc)) from exc
    if scope not in ("GLOBAL", "PRODUCT") or (scope == "PRODUCT" and not codes):
        raise HTTPException(400, "Product-scoped documents need at least one product code")
    key = make_key("knowledge", file.filename or "policy")
    get_storage(db).put(key, data, guess_type(file.filename or ""))
    doc = KnowledgeDocument(title=title, description=description or None, doc_type=doc_type, scope=scope,
                            product_codes=codes, version_label=version_label or None, effective_date=eff,
                            filename=file.filename or "policy", storage_key=key, mime_type=guess_type(file.filename or ""),
                            status="PROCESSING", uploaded_by_id=user.id)
    db.add(doc)
    db.flush()
    audit(db, user, "knowledge.uploaded", "knowledge_document", doc.id, {"title": title}, client_ip(request))
    db.commit()
    dispatch("index_document", doc.id)
    db.refresh(doc)
    return knowledge_out(doc)


class KnowledgeUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    is_active: bool | None = None
    scope: str | None = None
    product_codes: list[str] | None = None
    version_label: str | None = None


@router.patch("/knowledge/{doc_id}", tags=["knowledge"])
def update_knowledge(doc_id: int, body: KnowledgeUpdate, request: Request, db: Session = Depends(get_db),
                     user: User = Depends(require_roles(*KB_ADMINS))):
    doc = db.get(KnowledgeDocument, doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(doc, k, v)
    audit(db, user, "knowledge.updated", "knowledge_document", doc.id, body.model_dump(exclude_unset=True),
          client_ip(request))
    db.commit()
    return knowledge_out(doc)


@router.post("/knowledge/{doc_id}/reindex", tags=["knowledge"])
def reindex(doc_id: int, db: Session = Depends(get_db), _: User = Depends(require_roles(*KB_ADMINS))):
    doc = db.get(KnowledgeDocument, doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    doc.status = "PROCESSING"
    db.commit()
    dispatch("index_document", doc.id)
    return knowledge_out(doc)


@router.delete("/knowledge/{doc_id}", tags=["knowledge"])
def delete_knowledge(doc_id: int, request: Request, db: Session = Depends(get_db),
                     user: User = Depends(require_roles(*KB_ADMINS))):
    doc = db.get(KnowledgeDocument, doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    db.delete(doc)
    audit(db, user, "knowledge.deleted", "knowledge_document", doc_id, {"title": doc.title}, client_ip(request))
    db.commit()
    return {"ok": True}


@router.get("/knowledge/{doc_id}/chunks", tags=["knowledge"])
def chunks(doc_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    rows = db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc_id)
                      .order_by(KnowledgeChunk.chunk_index)).all()
    return [{"ref": f"KB-{doc_id}#{c.chunk_index}", "heading": c.heading, "content": c.content} for c in rows]


@router.get("/knowledge/{doc_id}/download", tags=["knowledge"])
def download_knowledge(doc_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    doc = db.get(KnowledgeDocument, doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    return Response(get_storage(db).get(doc.storage_key), media_type=doc.mime_type or "application/octet-stream",
                    headers={"Content-Disposition": f'inline; filename="{doc.filename}"'})


class SearchIn(BaseModel):
    query: str
    product_code: str | None = None
    top_k: int | None = None


@router.post("/knowledge/search", tags=["knowledge"])
def search(body: SearchIn, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return rag.search(db, body.query, body.product_code, body.top_k)


@router.post("/knowledge/ask", tags=["knowledge"])
def ask(body: SearchIn, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    if not body.query.strip():
        raise HTTPException(400, "Ask a question")
    return ask_policy(db, body.query.strip(), body.product_code)
