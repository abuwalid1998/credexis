"""Fillable-PDF contract engine.

Templates are AcroForm PDFs authored by the bank's legal team in any PDF tool.
Each form field is filled from an expression evaluated against the application
context (see app.core.expressions). Fields named after a context path with
``__`` as separator (e.g. ``customer__full_name`` for ``customer.full_name``)
are auto-mapped without configuration. (PDF reserves "." in field names for
field hierarchies, hence the double underscore.)
"""
from __future__ import annotations

import io
import logging
from typing import Any

from pypdf import PdfReader, PdfWriter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.expressions import ExpressionError, evaluate
from app.models import ContractTemplate, GeneratedContract, LoanApplication
from app.services.storage import get_storage, make_key

log = logging.getLogger(__name__)

_FIELD_TYPES = {"/Tx": "text", "/Btn": "checkbox", "/Ch": "choice", "/Sig": "signature"}


def discover_fields(pdf_bytes: bytes) -> list[dict[str, Any]]:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    fields = reader.get_fields() or {}
    out = []
    for name, f in fields.items():
        ftype = _FIELD_TYPES.get(str(f.get("/FT")), "text")
        if f.get("/Kids") and not f.get("/FT"):
            continue  # parent container
        out.append({"name": name, "type": ftype, "default": str(f.get("/V") or "") or None,
                    "options": [str(o) for o in (f.get("/Opt") or [])][:50]})
    return out


def _format(value: Any, field_type: str) -> str | None:
    if value is None or value == "":
        return None
    if field_type == "checkbox":
        return "/Yes" if value not in (False, "false", "no", "0", 0) else "/Off"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, float):
        return f"{value:,.2f}"
    if isinstance(value, list):
        return "\n".join(str(v) for v in value if v not in (None, ""))
    return str(value)


def resolve_values(template: ContractTemplate, ctx: dict[str, Any]) -> tuple[dict[str, str], list[str], list[str]]:
    """Returns (values, unfilled_fields, errors)."""
    values: dict[str, str] = {}
    unfilled: list[str] = []
    errors: list[str] = []
    mappings = template.field_mappings or {}
    for field in template.fields or []:
        name, ftype = field["name"], field.get("type", "text")
        if ftype == "signature":
            continue
        expr = (mappings.get(name) or "").strip()
        raw = None
        try:
            if expr:
                raw = evaluate(expr, ctx)
            elif "__" in name or name in ctx:
                # convention-based auto-mapping: field "customer__full_name" -> customer.full_name
                raw = evaluate(name.replace("__", "."), ctx)
        except ExpressionError as exc:
            errors.append(f"{name}: {exc}")
        formatted = _format(raw, ftype)
        if formatted is None:
            unfilled.append(name)
        else:
            values[name] = formatted
    return values, unfilled, errors


def fill_pdf(pdf_bytes: bytes, values: dict[str, str], flatten: bool = False) -> bytes:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter(clone_from=reader)
    for page in writer.pages:
        if page.get("/Annots"):
            writer.update_page_form_field_values(page, values, auto_regenerate=False, flatten=flatten)
    writer.set_need_appearances_writer(True)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def select_templates(db: Session, product_config: dict[str, Any], ctx: dict[str, Any]) -> list[ContractTemplate]:
    bindings = sorted(product_config.get("contracts") or [], key=lambda b: b.get("order", 0))
    selected = []
    for b in bindings:
        cond = b.get("condition")
        try:
            if cond and not evaluate(cond, ctx):
                continue
        except ExpressionError as exc:
            log.warning("Contract binding condition error for %s: %s", b.get("template_code"), exc)
            continue
        tpl = db.scalar(select(ContractTemplate).where(ContractTemplate.code == b["template_code"],
                                                       ContractTemplate.is_active.is_(True)))
        if tpl:
            selected.append(tpl)
    return selected


def generate_contracts(db: Session, app: LoanApplication, ctx: dict[str, Any], generated_by: str) -> list[GeneratedContract]:
    storage = get_storage(db)
    cfg = (app.product_snapshot or {}).get("config") or {}
    for old in app.contracts:
        if old.status != "SUPERSEDED":
            old.status = "SUPERSEDED"
    templates = select_templates(db, cfg, ctx)
    created = []
    terms_snapshot = (app.approval or {}).get("terms") or {}
    for tpl in templates:
        values, unfilled, errors = resolve_values(tpl, ctx)
        pdf = fill_pdf(storage.get(tpl.storage_key), values, flatten=tpl.flatten_output)
        filename = f"{app.reference}_{tpl.code}.pdf"
        key = make_key(f"applications/{app.id}/contracts", filename)
        storage.put(key, pdf, "application/pdf")
        gc = GeneratedContract(application_id=app.id, template_id=tpl.id, template_code=tpl.code,
                               template_name=tpl.name, template_version=tpl.version, filename=filename,
                               storage_key=key, field_values={**values, "_terms": terms_snapshot, "_errors": errors},
                               unfilled_fields=unfilled, requires_signature=tpl.requires_signature,
                               generated_by=generated_by)
        db.add(gc)
        created.append(gc)
    db.flush()
    return created
