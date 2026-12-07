"""System settings & integration registry with code-level defaults.

Values stored in the database override the defaults key-by-key (deep merge),
so new default keys introduced by upgrades appear automatically.
"""
from __future__ import annotations

import copy
from typing import Any

from sqlalchemy.orm import Session

from app.ai.prompts import DEFAULT_PROMPTS
from app.core.config import settings as env
from app.core.database import utcnow
from app.core.security import decrypt_secret, encrypt_secret, mask_secret
from app.models import Integration, SystemSetting

DEFAULT_MODEL = "claude-opus-5-5"

WORKFLOW_STAGES = [
    "SUBMITTED", "PENDING_ASSIGNMENT", "UNDER_ANALYSIS", "PENDING_APPROVAL",
    "CONTRACT_PREPARATION", "PENDING_QC", "QC_RETURNED", "PENDING_EXECUTION", "RETURNED_FOR_INFO",
]

DEFAULT_SETTINGS: dict[str, dict[str, Any]] = {
    "institution": {
        "name": "Your Bank",
        "legal_name": "Your Bank P.L.C.",
        "short_name": "YB",
        "address": "Head Office, Main Street",
        "city": "",
        "country": "",
        "phone": "",
        "email": "",
        "website": "",
        "license_number": "",
        "default_currency": "USD",
        "supported_currencies": ["USD", "EUR"],
        "timezone": "UTC",
        "primary_color": "#0B3D91",
        "logo_storage_key": None,
    },
    "workflow": {
        "reference_prefix": "LN",
        "sla_hours": {
            "PENDING_ASSIGNMENT": 4, "UNDER_ANALYSIS": 24, "PENDING_APPROVAL": 16, "CONTRACT_PREPARATION": 72,
            "PENDING_QC": 8, "QC_RETURNED": 48, "PENDING_EXECUTION": 8, "RETURNED_FOR_INFO": 72,
        },
        # Ordered tiers. The first tier whose up_to_amount >= approved amount (or null) decides the approver.
        "approval_authority": [
            {"up_to_amount": None, "role": "CHIEF_CREDIT_OFFICER", "label": "Chief Credit Officer"},
        ],
        "require_signed_contracts_for_qc": True,
        "require_ai_overview_before_assignment": False,
        "allow_originator_cancel": True,
        "max_qc_returns_before_escalation": 3,
        # Role that approves or rejects policy exceptions requested by credit analysts.
        "exception_approver_role": "CHIEF_CREDIT_OFFICER",
    },
    "reporting": {
        # Upper bounds (days past due) of the arrears buckets; anything above the last is the final bucket.
        "dpd_buckets": [30, 60, 90],
        # Repayment status older than this is refreshed from core banking when a report is opened.
        "performance_max_age_hours": 24,
    },
    "agents": {
        "credit_overview": {
            "enabled": True, "model": DEFAULT_MODEL, "effort": "high", "max_tokens": 16000, "max_iterations": 14,
            "use_fallbacks": True, "system_prompt": DEFAULT_PROMPTS["credit_overview"],
        },
        "contract": {
            "enabled": True, "model": DEFAULT_MODEL, "effort": "medium", "max_tokens": 8000, "max_iterations": 6,
            "use_fallbacks": True, "draft_special_conditions": True, "system_prompt": DEFAULT_PROMPTS["contract"],
        },
        "qc": {
            "enabled": True, "model": DEFAULT_MODEL, "effort": "medium", "max_tokens": 12000, "max_iterations": 12,
            "use_fallbacks": True, "system_prompt": DEFAULT_PROMPTS["qc"],
        },
        "policy_assistant": {
            "enabled": True, "model": DEFAULT_MODEL, "effort": "medium", "max_tokens": 6000, "max_iterations": 6,
            "use_fallbacks": True, "system_prompt": DEFAULT_PROMPTS["policy_assistant"],
        },
    },
    "rag": {"chunk_size": 1400, "chunk_overlap": 200, "top_k": 6, "min_score": 0.05},
    "security": {"password_min_length": 10, "max_failed_logins": 5, "lockout_minutes": 15},
}

INTEGRATION_DEFAULTS: dict[str, dict[str, Any]] = {
    "llm": {
        "label": "Large Language Model",
        "description": "Reasoning engine for the AI agents. Anthropic Claude (cloud), any OpenAI-compatible "
                       "endpoint (e.g. on-premise vLLM / Ollama), or Deterministic mode (no external calls).",
        "enabled": True,
        "config": {"provider": "offline", "base_url": "", "default_model": DEFAULT_MODEL, "timeout_seconds": 300},
        "secret_fields": ["api_key"],
    },
    "embeddings": {
        "label": "Embeddings (RAG)",
        "description": "Vectorizes policy documents. 'local' is a built-in lexical-semantic hashing model "
                       "that runs fully on-premise; 'openai_compatible' calls an embeddings endpoint.",
        "enabled": True,
        "config": {"provider": "local", "base_url": "", "model": "text-embedding-3-small", "dimensions": 768},
        "secret_fields": ["api_key"],
    },
    "core_banking": {
        "label": "Core Banking System",
        "description": "Customer profile, existing exposure and loan booking. 'mock' simulates responses.",
        "enabled": True,
        "config": {"mode": "mock", "base_url": "", "timeout_seconds": 20, "auth_header": "Authorization"},
        "secret_fields": ["api_key"],
    },
    "credit_bureau": {
        "label": "Credit Bureau",
        "description": "Credit score, delinquencies and external obligations. 'mock' simulates responses.",
        "enabled": True,
        "config": {"mode": "mock", "base_url": "", "timeout_seconds": 20, "auth_header": "Authorization"},
        "secret_fields": ["api_key"],
    },
    "smtp": {
        "label": "E-mail (SMTP)",
        "description": "Workflow e-mail notifications in addition to in-app notifications.",
        "enabled": False,
        "config": {"host": "", "port": 587, "username": "", "from_email": "", "use_tls": True},
        "secret_fields": ["password"],
    },
    "storage": {
        "label": "Document Storage",
        "description": "Where documents, templates and generated contracts are stored: local volume or "
                       "S3-compatible object storage (AWS S3, MinIO, Ceph ...).",
        "enabled": True,
        "config": {"backend": "local", "bucket": "", "endpoint_url": "", "region": "", "prefix": "credexis/"},
        "secret_fields": ["access_key_id", "secret_access_key"],
    },
}


def deep_merge(base: dict, override: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def get_setting(db: Session, key: str) -> dict[str, Any]:
    row = db.get(SystemSetting, key)
    return deep_merge(DEFAULT_SETTINGS.get(key, {}), row.value if row else {})


def put_setting(db: Session, key: str, value: dict[str, Any], user_id: int | None = None) -> dict[str, Any]:
    if key not in DEFAULT_SETTINGS:
        raise KeyError(key)
    row = db.get(SystemSetting, key)
    if row is None:
        row = SystemSetting(key=key, value={})
        db.add(row)
    row.value = deep_merge(row.value or {}, value)
    row.updated_by_id = user_id
    db.flush()
    return get_setting(db, key)


def get_agent_settings(db: Session, agent: str) -> dict[str, Any]:
    return get_setting(db, "agents").get(agent, {})


# --------------------------------------------------------------- integrations ---

def _row(db: Session, key: str) -> Integration:
    if key not in INTEGRATION_DEFAULTS:
        raise KeyError(key)
    row = db.get(Integration, key)
    if row is None:
        d = INTEGRATION_DEFAULTS[key]
        row = Integration(key=key, enabled=d["enabled"], config=copy.deepcopy(d["config"]), secrets_encrypted={})
        if key == "llm" and env.anthropic_api_key:
            row.config = {**row.config, "provider": "anthropic"}
            row.secrets_encrypted = {"api_key": encrypt_secret(env.anthropic_api_key)}
        db.add(row)
        db.flush()
    return row


def get_integration(db: Session, key: str) -> dict[str, Any]:
    """Internal view, secrets decrypted. Never return this from the API."""
    row = _row(db, key)
    cfg = deep_merge(INTEGRATION_DEFAULTS[key]["config"], row.config or {})
    secrets = {k: decrypt_secret(v) for k, v in (row.secrets_encrypted or {}).items() if v}
    return {"key": key, "enabled": row.enabled, "config": cfg, "secrets": secrets}


def integration_public(db: Session, key: str) -> dict[str, Any]:
    row = _row(db, key)
    d = INTEGRATION_DEFAULTS[key]
    data = get_integration(db, key)
    return {
        "key": key, "label": d["label"], "description": d["description"], "enabled": row.enabled,
        "config": data["config"],
        "secrets": {f: {"is_set": bool(data["secrets"].get(f)), "masked": mask_secret(data["secrets"].get(f, ""))}
                    for f in d["secret_fields"]},
        "last_test_at": row.last_test_at, "last_test_ok": row.last_test_ok, "last_test_message": row.last_test_message,
    }


def update_integration(db: Session, key: str, enabled: bool | None, config: dict | None,
                       secrets: dict[str, str | None] | None, user_id: int | None) -> dict[str, Any]:
    row = _row(db, key)
    if enabled is not None:
        row.enabled = enabled
    if config is not None:
        row.config = deep_merge(row.config or {}, config)
    if secrets:
        enc = dict(row.secrets_encrypted or {})
        for field, value in secrets.items():
            if field not in INTEGRATION_DEFAULTS[key]["secret_fields"]:
                continue
            if value is None or value == "":
                continue  # empty means "keep existing"
            if value == "__CLEAR__":
                enc.pop(field, None)
            else:
                enc[field] = encrypt_secret(value)
        row.secrets_encrypted = enc
    row.updated_by_id = user_id
    db.flush()
    return integration_public(db, key)


def record_integration_test(db: Session, key: str, ok: bool, message: str) -> None:
    row = _row(db, key)
    row.last_test_at = utcnow()
    row.last_test_ok = ok
    row.last_test_message = message[:2000]
    db.flush()
