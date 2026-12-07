from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, get_current_user, require_roles
from app.api.serializers import product_out
from app.core.database import get_db, utcnow
from app.core.expressions import FUNCTIONS, ExpressionError, evaluate, flatten_paths
from app.core.security import Role
from app.models import ContractTemplate, Product, User
from app.schemas.product import (COLLATERAL_TYPES, EMPLOYMENT_TYPES, PRODUCT_CATEGORIES, ProductConfig, ProductIn,
                                 ProductUpdate)
from app.services.audit import audit
from app.services.policy_engine import build_context, evaluate_rules
from app.services.samples import sample_application
from app.services.settings_service import get_setting

router = APIRouter(tags=["products"])
PRODUCT_ADMINS = (Role.HEAD_OF_CREDIT,)


@router.get("/products/meta")
def meta(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    ctx = build_context(sample_application(), get_setting(db, "institution"))
    templates = db.scalars(select(ContractTemplate).where(ContractTemplate.is_active.is_(True))
                           .order_by(ContractTemplate.name)).all()
    return {
        "categories": PRODUCT_CATEGORIES, "collateral_types": COLLATERAL_TYPES, "employment_types": EMPLOYMENT_TYPES,
        "variables": flatten_paths(ctx), "functions": sorted(FUNCTIONS),
        "templates": [{"code": t.code, "name": t.name} for t in templates],
        "default_config": ProductConfig().model_dump(),
    }


@router.get("/products")
def list_products(status: str | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = select(Product).order_by(Product.name)
    if status:
        q = q.where(Product.status == status)
    elif not user.has_role(Role.HEAD_OF_CREDIT, Role.ADMIN, Role.AUDITOR, Role.CHIEF_CREDIT_OFFICER):
        q = q.where(Product.status == "ACTIVE")
    return [product_out(p) for p in db.scalars(q).all()]


@router.get("/products/{product_id}")
def get_product(product_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    p = db.get(Product, product_id)
    if not p:
        raise HTTPException(404, "Product not found")
    return product_out(p)


@router.post("/products", status_code=201)
def create_product(body: ProductIn, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(require_roles(*PRODUCT_ADMINS))):
    if db.scalar(select(Product).where(Product.code == body.code)):
        raise HTTPException(409, f"Product code {body.code} already exists")
    p = Product(code=body.code, name=body.name, description=body.description, category=body.category,
                currency=body.currency.upper(), status="DRAFT", version=1, config=body.config.model_dump(),
                created_by_id=user.id, updated_by_id=user.id)
    db.add(p)
    db.flush()
    audit(db, user, "product.created", "product", p.id, {"code": p.code}, client_ip(request))
    db.commit()
    return product_out(p)


@router.put("/products/{product_id}")
def update_product(product_id: int, body: ProductUpdate, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(require_roles(*PRODUCT_ADMINS))):
    p = db.get(Product, product_id)
    if not p:
        raise HTTPException(404, "Product not found")
    changes = body.model_dump(exclude_unset=True)
    for k in ("name", "description", "category"):
        if k in changes and changes[k] is not None:
            setattr(p, k, changes[k])
    if changes.get("currency"):
        p.currency = changes["currency"].upper()
    if body.config is not None:
        p.config = body.config.model_dump()
    if p.status == "ACTIVE":
        p.version += 1  # live applications keep the snapshot of the version they were submitted under
    p.updated_by_id = user.id
    audit(db, user, "product.updated", "product", p.id, {"code": p.code, "version": p.version}, client_ip(request))
    db.commit()
    return product_out(p)


@router.post("/products/{product_id}/{op}")
def product_op(product_id: int, op: str, request: Request, db: Session = Depends(get_db),
               user: User = Depends(require_roles(*PRODUCT_ADMINS))):
    p = db.get(Product, product_id)
    if not p:
        raise HTTPException(404, "Product not found")
    if op == "activate":
        cfg = ProductConfig.model_validate(p.config)
        missing = [b.template_code for b in cfg.contracts if not db.scalar(
            select(ContractTemplate).where(ContractTemplate.code == b.template_code, ContractTemplate.is_active.is_(True)))]
        if missing:
            raise HTTPException(400, f"Contract templates not found or inactive: {', '.join(missing)}")
        p.status, p.activated_at = "ACTIVE", utcnow()
    elif op == "deactivate":
        p.status = "INACTIVE"
    elif op == "clone":
        base = f"{p.code}-COPY"
        code, n = base, 1
        while db.scalar(select(Product).where(Product.code == code)):
            n += 1
            code = f"{base}{n}"
        clone = Product(code=code, name=f"{p.name} (copy)", description=p.description, category=p.category,
                        currency=p.currency, status="DRAFT", version=1, config=p.config, created_by_id=user.id,
                        updated_by_id=user.id)
        db.add(clone)
        db.flush()
        audit(db, user, "product.cloned", "product", clone.id, {"from": p.code, "code": code}, client_ip(request))
        db.commit()
        return product_out(clone)
    else:
        raise HTTPException(404, "Unknown operation")
    audit(db, user, f"product.{op}", "product", p.id, {"code": p.code}, client_ip(request))
    db.commit()
    return product_out(p)


class ExpressionTest(BaseModel):
    expression: str
    product_id: int | None = None


@router.post("/expressions/test", tags=["products"])
def test_expression(body: ExpressionTest, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    product = db.get(Product, body.product_id) if body.product_id else None
    ctx = build_context(sample_application(product), get_setting(db, "institution"))
    try:
        return {"ok": True, "result": evaluate(body.expression, ctx)}
    except ExpressionError as exc:
        return {"ok": False, "error": str(exc)}


@router.post("/products/{product_id}/simulate")
def simulate(product_id: int, body: dict[str, Any], db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    """Run the product's rules against a sample (or provided) application payload."""
    p = db.get(Product, product_id)
    if not p:
        raise HTTPException(404, "Product not found")
    app = sample_application(p)
    if body.get("data"):
        app.data = body["data"]
    ctx = build_context(app, get_setting(db, "institution"), terms=body.get("terms"))
    return {"metrics": ctx["metrics"], "rules": evaluate_rules(ctx, p.config)}
