import secrets
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError, InvalidHashError
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.core.config import settings

_ph = PasswordHasher()
_session_serializer = URLSafeTimedSerializer(settings.SESSION_SECRET, salt="kmgs-session")
_csrf_serializer = URLSafeTimedSerializer(settings.CSRF_SECRET, salt="kmgs-csrf")

SESSION_COOKIE_NAME = "kmgs_session"
CSRF_COOKIE_NAME = "kmgs_csrf"


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    if not password or not password_hash:
        return False
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_session_token(user_id: int, role: str) -> str:
    """Create a signed session token stored in an HttpOnly cookie."""
    payload = {"uid": user_id, "role": role, "nonce": secrets.token_hex(8)}
    return _session_serializer.dumps(payload)


def verify_session_token(token: str) -> dict[str, Any] | None:
    """Decode and validate a signed session token."""
    if not token:
        return None
    try:
        data = _session_serializer.loads(token, max_age=settings.SESSION_MAX_AGE)
        if isinstance(data, dict) and "uid" in data:
            return data
        return None
    except (BadSignature, SignatureExpired):
        return None


def generate_csrf_token(session_hint: str = "") -> str:
    """Create a signed CSRF token bound to a random salt/hint."""
    payload = {"nonce": secrets.token_urlsafe(16), "hint": session_hint[:32]}
    return _csrf_serializer.dumps(payload)


def validate_csrf_token(form_token: str | None, cookie_token: str | None) -> bool:
    """Validate double-submit signed CSRF tokens."""
    if not form_token or not cookie_token:
        return False
    if not secrets.compare_digest(form_token, cookie_token):
        return False
    try:
        _csrf_serializer.loads(form_token, max_age=settings.SESSION_MAX_AGE)
        return True
    except (BadSignature, SignatureExpired):
        return False
