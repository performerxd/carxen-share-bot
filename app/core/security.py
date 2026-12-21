"""Security helpers: password verification/hashing and signed web sessions."""
import hashlib
import hmac
import secrets
from typing import Any

import bcrypt
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.core.config import settings

_SESSION_SALT = "admin-session-v1"
SESSION_MAX_AGE_SECONDS = 12 * 60 * 60  # 12 hours


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_admin_password(password: str) -> bool:
    """Verify against ADMIN_PASSWORD_HASH (preferred) or ADMIN_PASSWORD."""
    if settings.admin_password_hash:
        try:
            return bcrypt.checkpw(password.encode("utf-8"), settings.admin_password_hash.encode("utf-8"))
        except ValueError:
            return False
    if settings.admin_password:
        return hmac.compare_digest(password, settings.admin_password)
    return False


def admin_auth_configured() -> bool:
    return bool(settings.admin_password_hash or settings.admin_password)


def session_version() -> str:
    """Fingerprint of the current admin credentials.

    Stored in every session token and checked on each request, so changing the
    admin username or password invalidates all previously issued sessions.
    """
    material = "|".join(
        [
            settings.admin_username or "",
            settings.admin_password_hash or "",
            settings.admin_password or "",
            settings.secret_key or "",
        ]
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.secret_key, salt=_SESSION_SALT)


def create_session_token(data: dict[str, Any]) -> str:
    return _serializer().dumps(data)


def read_session_token(token: str) -> dict[str, Any] | None:
    try:
        payload = _serializer().loads(token, max_age=SESSION_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired):
        return None
    return payload if isinstance(payload, dict) else None


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def verify_csrf(expected: str, provided: str | None) -> bool:
    return bool(provided) and hmac.compare_digest(expected, provided)
