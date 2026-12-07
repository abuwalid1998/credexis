from __future__ import annotations

import secrets as pysecrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, get_current_user, require_roles
from app.api.serializers import user_brief, user_out
from app.core.database import get_db, utcnow
from app.core.security import (ROLE_LABELS, Role, create_access_token, hash_password, validate_password_strength,
                               verify_password)
from app.models import Notification, User
from app.services.audit import audit
from app.services.settings_service import get_setting

router = APIRouter()


class LoginIn(BaseModel):
    email: str
    password: str


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


@router.post("/auth/login", tags=["auth"])
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    sec = get_setting(db, "security")
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.strip().lower()))
    now = utcnow()
    if user and user.locked_until and user.locked_until > now:
        raise HTTPException(423, "Account temporarily locked after repeated failed sign-ins. Try again later.")
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        if user:
            user.failed_logins += 1
            if user.failed_logins >= int(sec["max_failed_logins"]):
                user.locked_until = now + timedelta(minutes=int(sec["lockout_minutes"]))
                user.failed_logins = 0
            audit(db, user, "auth.login_failed", "user", user.id, ip=client_ip(request))
            db.commit()
        raise HTTPException(401, "Invalid e-mail or password")
    user.failed_logins, user.locked_until, user.last_login_at = 0, None, now
    audit(db, user, "auth.login", "user", user.id, ip=client_ip(request))
    db.commit()
    return {"access_token": create_access_token(str(user.id), user.roles or []), "token_type": "bearer",
            "user": user_out(user)}


@router.get("/auth/me", tags=["auth"])
def me(user: User = Depends(get_current_user)):
    return user_out(user)


@router.post("/auth/change-password", tags=["auth"])
def change_password(body: ChangePasswordIn, request: Request, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    err = validate_password_strength(body.new_password, int(get_setting(db, "security")["password_min_length"]))
    if err:
        raise HTTPException(400, err)
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    audit(db, user, "auth.password_changed", "user", user.id, ip=client_ip(request))
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------- users ---

class UserIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2)
    roles: list[Role]
    branch: str | None = None
    department: str | None = None
    phone: str | None = None
    employee_number: str | None = None
    password: str | None = None


class UserUpdate(BaseModel):
    full_name: str | None = None
    roles: list[Role] | None = None
    branch: str | None = None
    department: str | None = None
    phone: str | None = None
    employee_number: str | None = None
    is_active: bool | None = None


@router.get("/users/roles", tags=["users"])
def roles(_: User = Depends(get_current_user)):
    return [{"value": r.value, "label": ROLE_LABELS[r]} for r in Role]


@router.get("/users", tags=["users"])
def list_users(db: Session = Depends(get_db), _: User = Depends(require_roles(Role.ADMIN, Role.AUDITOR))):
    return [user_out(u) for u in db.scalars(select(User).order_by(User.full_name)).all()]


@router.get("/users/lookup", tags=["users"])
def lookup_users(role: Role, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    users = [u for u in db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.full_name)).all()
             if role in (u.roles or [])]
    return [user_brief(u) | {"branch": u.branch} for u in users]


@router.post("/users", tags=["users"], status_code=201)
def create_user(body: UserIn, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_roles(Role.ADMIN))):
    if db.scalar(select(User).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(409, "A user with this e-mail already exists")
    temp = body.password or (pysecrets.token_urlsafe(9) + "a1!")
    err = validate_password_strength(temp, int(get_setting(db, "security")["password_min_length"]))
    if err:
        raise HTTPException(400, err)
    user = User(email=body.email.lower(), full_name=body.full_name, roles=[r.value for r in body.roles],
                branch=body.branch, department=body.department, phone=body.phone,
                employee_number=body.employee_number, password_hash=hash_password(temp), must_change_password=True)
    db.add(user)
    db.flush()
    audit(db, admin, "user.created", "user", user.id, {"email": user.email, "roles": user.roles}, client_ip(request))
    db.commit()
    return {**user_out(user), "temporary_password": None if body.password else temp}


@router.patch("/users/{user_id}", tags=["users"])
def update_user(user_id: int, body: UserUpdate, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_roles(Role.ADMIN))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    changes = body.model_dump(exclude_unset=True)
    if "roles" in changes:
        changes["roles"] = [r.value if hasattr(r, "value") else r for r in changes["roles"]]
        if user.id == admin.id and Role.ADMIN not in changes["roles"]:
            raise HTTPException(400, "You cannot remove your own administrator role")
    if changes.get("is_active") is False and user.id == admin.id:
        raise HTTPException(400, "You cannot deactivate your own account")
    for k, v in changes.items():
        setattr(user, k, v)
    audit(db, admin, "user.updated", "user", user.id, changes, client_ip(request))
    db.commit()
    return user_out(user)


@router.post("/users/{user_id}/reset-password", tags=["users"])
def reset_password(user_id: int, request: Request, db: Session = Depends(get_db),
                   admin: User = Depends(require_roles(Role.ADMIN))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    temp = pysecrets.token_urlsafe(9) + "a1!"
    user.password_hash, user.must_change_password, user.locked_until, user.failed_logins = hash_password(temp), True, None, 0
    audit(db, admin, "user.password_reset", "user", user.id, ip=client_ip(request))
    db.commit()
    return {"temporary_password": temp}


# ----------------------------------------------------------- notifications ---

@router.get("/notifications", tags=["notifications"])
def notifications(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id)
                      .order_by(Notification.id.desc()).limit(50)).all()
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == user.id,
                                                                             Notification.is_read.is_(False)))
    return {"unread": unread, "items": [{"id": n.id, "title": n.title, "body": n.body, "link": n.link,
                                          "is_read": n.is_read, "created_at": n.created_at} for n in rows]}


@router.post("/notifications/read-all", tags=["notifications"])
def read_all(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    for n in db.scalars(select(Notification).where(Notification.user_id == user.id,
                                                   Notification.is_read.is_(False))).all():
        n.is_read = True
    db.commit()
    return {"ok": True}


@router.post("/notifications/{notification_id}/read", tags=["notifications"])
def read_one(notification_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    n = db.get(Notification, notification_id)
    if n and n.user_id == user.id:
        n.is_read = True
        db.commit()
    return {"ok": True}
