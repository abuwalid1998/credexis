from __future__ import annotations

from typing import Any

from app.core.security import ROLE_LABELS
from app.models import (ApplicationDocument, ContractTemplate, GeneratedContract, KnowledgeDocument, LoanApplication,
                        Product, User)
from app.services.workflow import STATUS_LABELS


def user_out(u: User | None) -> dict[str, Any] | None:
    if u is None:
        return None
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "roles": u.roles or [],
            "role_labels": [ROLE_LABELS.get(r, r) for r in (u.roles or [])], "branch": u.branch,
            "department": u.department, "phone": u.phone, "employee_number": u.employee_number,
            "is_active": u.is_active, "must_change_password": u.must_change_password,
            "last_login_at": u.last_login_at, "created_at": u.created_at}


def user_brief(u: User | None) -> dict[str, Any] | None:
    return {"id": u.id, "full_name": u.full_name, "email": u.email} if u else None


def product_out(p: Product) -> dict[str, Any]:
    return {"id": p.id, "code": p.code, "name": p.name, "description": p.description, "category": p.category,
            "segment": p.segment, "currency": p.currency, "status": p.status, "version": p.version, "config": p.config,
            "activated_at": p.activated_at, "created_at": p.created_at, "updated_at": p.updated_at}


def product_snapshot(p: Product) -> dict[str, Any]:
    return {"id": p.id, "code": p.code, "name": p.name, "category": p.category, "currency": p.currency,
            "version": p.version, "config": p.config}


def document_out(d: ApplicationDocument) -> dict[str, Any]:
    return {"id": d.id, "doc_type": d.doc_type, "category": d.category, "filename": d.filename,
            "mime_type": d.mime_type, "size_bytes": d.size_bytes, "uploaded_by_name": d.uploaded_by_name,
            "created_at": d.created_at, "has_text": bool(d.extracted_text)}


def contract_out(c: GeneratedContract) -> dict[str, Any]:
    return {"id": c.id, "template_code": c.template_code, "template_name": c.template_name,
            "template_version": c.template_version, "filename": c.filename, "status": c.status,
            "requires_signature": c.requires_signature, "signed_document_id": c.signed_document_id,
            "unfilled_fields": c.unfilled_fields, "generated_by": c.generated_by, "created_at": c.created_at,
            "field_values": {k: v for k, v in (c.field_values or {}).items() if not k.startswith("_")}}


def template_out(t: ContractTemplate) -> dict[str, Any]:
    return {"id": t.id, "code": t.code, "name": t.name, "description": t.description, "language": t.language,
            "filename": t.filename, "fields": t.fields, "field_mappings": t.field_mappings,
            "requires_signature": t.requires_signature, "flatten_output": t.flatten_output, "is_active": t.is_active,
            "version": t.version, "created_at": t.created_at, "updated_at": t.updated_at}


def knowledge_out(k: KnowledgeDocument) -> dict[str, Any]:
    return {"id": k.id, "title": k.title, "description": k.description, "doc_type": k.doc_type, "scope": k.scope,
            "product_codes": k.product_codes, "version_label": k.version_label, "effective_date": k.effective_date,
            "filename": k.filename, "status": k.status, "error": k.error, "chunk_count": k.chunk_count,
            "embedding_model": k.embedding_model, "is_active": k.is_active, "created_at": k.created_at,
            "updated_at": k.updated_at}


def application_summary(a: LoanApplication, overdue: bool = False) -> dict[str, Any]:
    return {"id": a.id, "reference": a.reference, "status": a.status, "status_label": STATUS_LABELS.get(a.status),
            "product_code": a.product_code, "product_name": (a.product_snapshot or {}).get("name"),
            "customer_name": a.customer_name, "national_id": a.national_id, "requested_amount": a.requested_amount,
            "approved_amount": ((a.approval or {}).get("terms") or {}).get("amount"),
            "currency": a.currency, "tenor_months": a.tenor_months, "branch": a.branch,
            "created_by": user_brief(a.created_by), "assigned_analyst": user_brief(a.assigned_analyst),
            "ai_overview_status": a.ai_overview_status,
            "ai_recommendation": (a.ai_overview or {}).get("recommendation"),
            "ai_risk_rating": (a.ai_overview or {}).get("risk_rating"),
            "submitted_at": a.submitted_at, "stage_entered_at": a.stage_entered_at, "created_at": a.created_at,
            "updated_at": a.updated_at, "overdue": overdue}
