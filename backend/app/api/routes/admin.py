from __future__ import annotations

import platform
from collections import Counter
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.embeddings import get_embedder
from app.ai.llm import LLMError, get_provider
from app.ai.prompts import DEFAULT_PROMPTS
from app.api.deps import client_ip, get_current_user, require_roles
from app.api.serializers import application_summary
from app.core.config import settings as env
from app.core.database import get_db, utcnow
from app.core.security import Role
from app.integrations.clients import CoreBankingClient, CreditBureauClient
from app.models import AgentRun, AuditLog, KnowledgeDocument, LoanApplication, Product, User
from app.services import workflow
from app.services.exceptions import authority_role
from app.services.audit import audit
from app.services.settings_service import (DEFAULT_SETTINGS, INTEGRATION_DEFAULTS, get_integration, get_setting,
                                           integration_public, put_setting, record_integration_test,
                                           update_integration)
from app.services.storage import StorageError, get_storage, make_key, validate_upload

router = APIRouter()
admin_only = require_roles(Role.ADMIN)

EDITABLE_SETTINGS = {"institution", "workflow", "rag", "security", "reporting"}


# ---------------------------------------------------------------- public ---

@router.get("/public/branding", tags=["public"])
def branding(db: Session = Depends(get_db)):
    inst = get_setting(db, "institution")
    return {"name": inst["name"], "short_name": inst["short_name"], "primary_color": inst["primary_color"],
            "has_logo": bool(inst.get("logo_storage_key")), "product": env.app_name,
            "demo": env.seed_demo_data and env.environment != "production"}


@router.get("/public/logo", tags=["public"])
def logo(db: Session = Depends(get_db)):
    key = get_setting(db, "institution").get("logo_storage_key")
    if not key:
        raise HTTPException(404, "No logo")
    data = get_storage(db).get(key)
    media = "image/svg+xml" if key.endswith(".svg") else "image/png" if key.endswith(".png") else "image/jpeg"
    return Response(data, media_type=media, headers={"Cache-Control": "max-age=300"})


# --------------------------------------------------------------- settings ---

@router.get("/admin/settings", tags=["admin"])
def all_settings(db: Session = Depends(get_db), _: User = Depends(require_roles(Role.ADMIN, Role.HEAD_OF_CREDIT))):
    return {k: get_setting(db, k) for k in EDITABLE_SETTINGS}


@router.get("/admin/settings/{key}", tags=["admin"])
def read_setting(key: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    if key not in EDITABLE_SETTINGS:
        raise HTTPException(404, "Unknown settings group")
    return get_setting(db, key)


@router.put("/admin/settings/{key}", tags=["admin"])
def write_setting(key: str, body: dict[str, Any], request: Request, db: Session = Depends(get_db),
                  user: User = Depends(admin_only)):
    if key not in EDITABLE_SETTINGS:
        raise HTTPException(404, "Unknown settings group")
    if key == "workflow" and "approval_authority" in body:
        tiers = body["approval_authority"] or []
        valid_roles = {r.value for r in Role}
        if not tiers or any(t.get("role") not in valid_roles for t in tiers):
            raise HTTPException(400, "Approval authority tiers need a valid role")
        if tiers[-1].get("up_to_amount") not in (None, ""):
            raise HTTPException(400, "The last approval tier must be unlimited (empty amount)")
    if key == "institution":
        body.pop("logo_storage_key", None)
    value = put_setting(db, key, body, user.id)
    audit(db, user, "settings.updated", "settings", key, {"keys": list(body)}, client_ip(request))
    db.commit()
    return value


@router.post("/admin/settings/institution/logo", tags=["admin"])
async def upload_logo(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                      user: User = Depends(admin_only)):
    data = await file.read()
    try:
        validate_upload(file.filename or "", data, {".png", ".jpg", ".jpeg", ".svg"})
    except StorageError as exc:
        raise HTTPException(400, str(exc)) from exc
    key = make_key("branding", file.filename or "logo.png")
    get_storage(db).put(key, data)
    put_setting(db, "institution", {"logo_storage_key": key}, user.id)
    audit(db, user, "settings.logo_uploaded", "settings", "institution", None, client_ip(request))
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ agents ---

@router.get("/admin/agents", tags=["admin"])
def agents(db: Session = Depends(get_db), _: User = Depends(admin_only)):
    cfg = get_setting(db, "agents")
    llm = get_integration(db, "llm")
    return {"agents": cfg, "default_prompts": DEFAULT_PROMPTS,
            "llm_provider": llm["config"].get("provider"), "llm_enabled": llm["enabled"],
            "effort_levels": ["default", "low", "medium", "high", "xhigh", "max"],
            "suggested_models": ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"]}


@router.put("/admin/agents/{agent}", tags=["admin"])
def update_agent(agent: str, body: dict[str, Any], request: Request, db: Session = Depends(get_db),
                 user: User = Depends(admin_only)):
    if agent not in DEFAULT_SETTINGS["agents"]:
        raise HTTPException(404, "Unknown agent")
    allowed = set(DEFAULT_SETTINGS["agents"][agent])
    clean = {k: v for k, v in body.items() if k in allowed}
    for k in ("max_tokens", "max_iterations"):
        if k in clean:
            clean[k] = max(1, min(int(clean[k]), 128000 if k == "max_tokens" else 40))
    value = put_setting(db, "agents", {agent: clean}, user.id)
    audit(db, user, "agent.updated", "agent", agent, {"keys": list(clean)}, client_ip(request))
    db.commit()
    return value[agent]


@router.post("/admin/agents/{agent}/reset-prompt", tags=["admin"])
def reset_prompt(agent: str, request: Request, db: Session = Depends(get_db), user: User = Depends(admin_only)):
    if agent not in DEFAULT_PROMPTS:
        raise HTTPException(404, "Unknown agent")
    value = put_setting(db, "agents", {agent: {"system_prompt": DEFAULT_PROMPTS[agent]}}, user.id)
    audit(db, user, "agent.prompt_reset", "agent", agent, None, client_ip(request))
    db.commit()
    return value[agent]


@router.get("/admin/agent-runs", tags=["admin"])
def agent_runs(limit: int = 100, db: Session = Depends(get_db), _: User = Depends(require_roles(Role.ADMIN, Role.AUDITOR))):
    rows = db.scalars(select(AgentRun).order_by(AgentRun.id.desc()).limit(min(limit, 500))).all()
    return [{"id": r.id, "application_id": r.application_id, "agent": r.agent, "status": r.status, "mode": r.mode,
             "provider": r.provider, "model": r.model, "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
             "error": r.error, "started_at": r.started_at, "finished_at": r.finished_at,
             "tool_calls": sum(1 for t in r.trace or [] if t.get("type") == "tool_call")} for r in rows]


# ------------------------------------------------------------ integrations ---

class IntegrationUpdate(BaseModel):
    enabled: bool | None = None
    config: dict[str, Any] | None = None
    secrets: dict[str, str | None] | None = None


@router.get("/admin/integrations", tags=["admin"])
def integrations(db: Session = Depends(get_db), _: User = Depends(admin_only)):
    out = [integration_public(db, k) for k in INTEGRATION_DEFAULTS]
    db.commit()
    return out


@router.put("/admin/integrations/{key}", tags=["admin"])
def put_integration(key: str, body: IntegrationUpdate, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(admin_only)):
    if key not in INTEGRATION_DEFAULTS:
        raise HTTPException(404, "Unknown integration")
    value = update_integration(db, key, body.enabled, body.config, body.secrets, user.id)
    audit(db, user, "integration.updated", "integration", key,
          {"config_keys": list((body.config or {}).keys()), "secrets_changed": [k for k, v in (body.secrets or {}).items() if v]},
          client_ip(request))
    db.commit()
    return value


@router.post("/admin/integrations/{key}/test", tags=["admin"])
def test_integration(key: str, request: Request, db: Session = Depends(get_db), user: User = Depends(admin_only)):
    try:
        if key == "llm":
            provider, model = get_provider(db)
            if provider is None:
                msg = "Deterministic mode (no LLM configured) - agents use rule-based analysis."
            else:
                model = get_setting(db, "agents")["credit_overview"].get("model") or model
                msg = provider.test(model)
        elif key == "embeddings":
            emb = get_embedder(db)
            vec = emb.embed(["debt burden ratio policy"])[0]
            msg = f"{emb.model_name}: {len(vec)} dimensions"
        elif key == "core_banking":
            msg = CoreBankingClient(db).test()
        elif key == "credit_bureau":
            msg = CreditBureauClient(db).test()
        elif key == "storage":
            msg = get_storage(db).check()
        elif key == "smtp":
            import smtplib

            cfg = get_integration(db, "smtp")
            if not cfg["config"].get("host"):
                raise ValueError("SMTP host is not configured")
            with smtplib.SMTP(cfg["config"]["host"], int(cfg["config"].get("port") or 587), timeout=10) as s:
                if cfg["config"].get("use_tls", True):
                    s.starttls()
                if cfg["config"].get("username"):
                    s.login(cfg["config"]["username"], cfg["secrets"].get("password", ""))
            msg = "SMTP connection and authentication succeeded"
        else:
            raise HTTPException(404, "Unknown integration")
        ok = True
    except HTTPException:
        raise
    except (LLMError, Exception) as exc:  # noqa: BLE001 - report any connector failure to the admin
        ok, msg = False, str(exc)[:500]
    record_integration_test(db, key, ok, msg)
    audit(db, user, "integration.tested", "integration", key, {"ok": ok}, client_ip(request))
    db.commit()
    return {"ok": ok, "message": msg}


# ------------------------------------------------------------------- audit ---

@router.get("/admin/audit-logs", tags=["admin"])
def audit_logs(action: str | None = None, entity_type: str | None = None, actor: str | None = None,
               page: int = 1, page_size: int = 50, db: Session = Depends(get_db),
               _: User = Depends(require_roles(Role.ADMIN, Role.AUDITOR))):
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"%{action}%"))
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if actor:
        stmt = stmt.where(AuditLog.actor_email.ilike(f"%{actor}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(AuditLog.id.desc()).offset((max(page, 1) - 1) * page_size).limit(min(page_size, 200))).all()
    return {"total": total, "items": [{"id": r.id, "actor_email": r.actor_email, "action": r.action,
                                       "entity_type": r.entity_type, "entity_id": r.entity_id, "details": r.details,
                                       "ip_address": r.ip_address, "created_at": r.created_at} for r in rows]}


@router.get("/admin/system-info", tags=["admin"])
def system_info(db: Session = Depends(get_db), _: User = Depends(admin_only)):
    return {"version": "1.0.0", "environment": env.environment, "database": db.bind.dialect.name,
            "task_mode": env.task_mode, "python": platform.python_version(),
            "users": db.scalar(select(func.count()).select_from(User)),
            "products": db.scalar(select(func.count()).select_from(Product)),
            "applications": db.scalar(select(func.count()).select_from(LoanApplication)),
            "knowledge_documents": db.scalar(select(func.count()).select_from(KnowledgeDocument))}


# --------------------------------------------------------------- dashboard ---

@router.get("/dashboard", tags=["dashboard"])
def dashboard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    apps = db.scalars(select(LoanApplication)).all()
    visible = [a for a in apps if workflow.can_view(a, user)]
    by_status = Counter(a.status for a in visible)
    queue = db.scalars(select(LoanApplication).where(workflow.queue_filter(user, authority_role(db)))
                       .order_by(LoanApplication.stage_entered_at.asc()).limit(10)).all()
    since = utcnow() - timedelta(days=30)
    recent = [a for a in visible if a.created_at and a.created_at >= since]
    executed = [a for a in visible if a.status == "EXECUTED"]
    tat = [(a.executed_at - a.submitted_at).total_seconds() / 3600 for a in executed if a.executed_at and a.submitted_at]
    decided = [a for a in visible if a.status in ("REJECTED",) or (a.approval or {}).get("decision") == "APPROVED"]
    approved = [a for a in decided if (a.approval or {}).get("decision") == "APPROVED"]
    ai_agree = [a for a in visible if (a.analyst_review or {}).get("ai_agreement") and not (a.analyst_review or {}).get("draft")]
    by_product = Counter(a.product_code for a in visible if a.status not in ("DRAFT", "CANCELLED"))
    return {
        "by_status": dict(by_status),
        "status_labels": workflow.STATUS_LABELS,
        "stages": workflow.STAGE_ORDER,
        "queue": [application_summary(a, workflow.overdue(db, a)) for a in queue],
        "queue_count": db.scalar(select(func.count()).select_from(LoanApplication).where(workflow.queue_filter(user, authority_role(db)))),
        "overdue_count": sum(1 for a in visible if workflow.overdue(db, a)),
        "kpis": {
            "pipeline_count": sum(v for k, v in by_status.items() if k not in workflow.FINAL_STATUSES | {"DRAFT"}),
            "pipeline_amount": round(sum(a.requested_amount for a in visible
                                         if a.status not in workflow.FINAL_STATUSES | {"DRAFT"}), 2),
            "applications_30d": len(recent),
            "executed_count": len(executed),
            "executed_amount": round(sum((a.execution or {}).get("disbursed_amount") or 0 for a in executed), 2),
            "approval_rate": round(len(approved) / len(decided) * 100, 1) if decided else None,
            "avg_tat_hours": round(sum(tat) / len(tat), 1) if tat else None,
            "ai_agreement_rate": round(sum(1 for a in ai_agree if a.analyst_review["ai_agreement"] == "AGREE")
                                       / len(ai_agree) * 100, 1) if ai_agree else None,
        },
        "by_product": dict(by_product),
    }
