from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Notification, User

log = logging.getLogger(__name__)


def audit(db: Session, actor: User | None, action: str, entity_type: str | None = None, entity_id: Any = None,
          details: dict | None = None, ip: str | None = None) -> None:
    db.add(AuditLog(actor_id=actor.id if actor else None, actor_email=actor.email if actor else "system",
                    action=action, entity_type=entity_type, entity_id=str(entity_id) if entity_id is not None else None,
                    details=details, ip_address=ip))


def notify_users(db: Session, users: list[User], title: str, body: str = "", link: str | None = None) -> None:
    seen = set()
    for u in users:
        if u and u.is_active and u.id not in seen:
            seen.add(u.id)
            db.add(Notification(user_id=u.id, title=title[:255], body=body, link=link))
    _send_email(db, [u for u in users if u and u.is_active], title, body, link)


def notify_role(db: Session, role: str, title: str, body: str = "", link: str | None = None) -> None:
    users = [u for u in db.scalars(select(User).where(User.is_active.is_(True))).all() if role in (u.roles or [])]
    notify_users(db, users, title, body, link)


def _send_email(db: Session, users: list[User], title: str, body: str, link: str | None) -> None:
    from app.services.settings_service import get_integration

    try:
        integ = get_integration(db, "smtp")
    except Exception:  # noqa: BLE001
        return
    cfg = integ["config"]
    if not integ["enabled"] or not cfg.get("host") or not users:
        return
    try:
        msg = EmailMessage()
        msg["Subject"] = f"[Credexis] {title}"
        msg["From"] = cfg.get("from_email") or cfg.get("username")
        msg["Bcc"] = ", ".join(u.email for u in users)
        msg.set_content(f"{body}\n\n{('Open: ' + link) if link else ''}")
        with smtplib.SMTP(cfg["host"], int(cfg.get("port") or 587), timeout=10) as smtp:
            if cfg.get("use_tls", True):
                smtp.starttls()
            if cfg.get("username"):
                smtp.login(cfg["username"], integ["secrets"].get("password", ""))
            smtp.send_message(msg)
    except Exception as exc:  # noqa: BLE001 - notifications must not break workflow
        log.warning("E-mail notification failed: %s", exc)
