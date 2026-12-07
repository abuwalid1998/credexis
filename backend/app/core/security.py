import base64
import hashlib
from datetime import timedelta
from enum import StrEnum

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings
from app.core.database import utcnow

ALGORITHM = "HS256"


class Role(StrEnum):
    ADMIN = "ADMIN"
    HEAD_OF_CREDIT = "HEAD_OF_CREDIT"
    CREDIT_ANALYST = "CREDIT_ANALYST"
    CHIEF_CREDIT_OFFICER = "CHIEF_CREDIT_OFFICER"
    RELATIONSHIP_MANAGER = "RELATIONSHIP_MANAGER"
    CUSTOMER_CARE = "CUSTOMER_CARE"
    SALES_OFFICER = "SALES_OFFICER"
    CREDIT_QC = "CREDIT_QC"
    OPERATIONS = "OPERATIONS"
    AUDITOR = "AUDITOR"


ROLE_LABELS = {
    Role.ADMIN: "System Administrator",
    Role.HEAD_OF_CREDIT: "Head of Credit",
    Role.CREDIT_ANALYST: "Credit Analyst",
    Role.CHIEF_CREDIT_OFFICER: "Chief Credit Officer",
    Role.RELATIONSHIP_MANAGER: "Relationship Manager",
    Role.CUSTOMER_CARE: "Customer Care Officer",
    Role.SALES_OFFICER: "Sales Officer",
    Role.CREDIT_QC: "Credit Quality Control",
    Role.OPERATIONS: "Operations",
    Role.AUDITOR: "Auditor (read-only)",
}

ORIGINATOR_ROLES = {Role.RELATIONSHIP_MANAGER, Role.CUSTOMER_CARE, Role.SALES_OFFICER}
CREDIT_ROLES = {Role.HEAD_OF_CREDIT, Role.CREDIT_ANALYST, Role.CHIEF_CREDIT_OFFICER}
BACK_OFFICE_ROLES = {Role.CREDIT_QC, Role.OPERATIONS}


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def validate_password_strength(password: str, min_length: int = 10) -> str | None:
    if len(password) < min_length:
        return f"Password must be at least {min_length} characters."
    checks = [any(c.islower() for c in password), any(c.isupper() for c in password),
              any(c.isdigit() for c in password), any(not c.isalnum() for c in password)]
    if sum(checks) < 3:
        return "Password must mix at least three of: lowercase, uppercase, digits, symbols."
    return None


def create_access_token(subject: str, roles: list[str], minutes: int | None = None) -> str:
    now = utcnow()
    payload = {
        "sub": subject,
        "roles": roles,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=minutes or settings.access_token_minutes)).timestamp()),
        "iss": "credexis",
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM], issuer="credexis")


# --- Secret encryption (integration credentials) ---------------------------------

def _fernet() -> Fernet:
    key = settings.encryption_key
    if not key:
        key = base64.urlsafe_b64encode(hashlib.sha256(("credexis:" + settings.secret_key).encode()).digest()).decode()
    return Fernet(key.encode())


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return ""


def mask_secret(value: str) -> str:
    if not value:
        return ""
    return ("•" * 8) + value[-4:] if len(value) > 6 else "•" * 8
