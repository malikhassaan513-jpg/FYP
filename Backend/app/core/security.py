"""Password hashing and JWT creation/verification.

Security notes:
- Passwords are hashed with bcrypt (never stored/returned in plain text).
- JWTs carry a `type` claim ("access" | "refresh") so a refresh token
  can never be used where an access token is expected, and vice versa.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from jwt import ExpiredSignatureError, InvalidTokenError

from app.core.config import settings

# --- Passwords ---------------------------------------------------------------

_DUMMY_HASH = bcrypt.hashpw(b"not-a-real-password", bcrypt.gensalt(rounds=4)).decode()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=settings.bcrypt_rounds)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-outcome verification; also returns False for oversized/invalid input."""
    if len(password.encode("utf-8")) > 72:  # bcrypt limit
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def fake_verify(password: str) -> None:
    """Burn the same CPU time as a real hash check when the user does not exist,
    so login timing does not reveal whether an email is registered."""
    bcrypt.checkpw(password.encode("utf-8")[:72], _DUMMY_HASH.encode())


# --- One-time tokens (password reset) ---------------------------------------

def generate_opaque_token() -> str:
    """URL-safe random token handed to the user (never stored in plain text)."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Deterministic hash for lookup of a stored token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# --- JWT ---------------------------------------------------------------------

def _create_token(user_id: int, role: str, token_type: str, lifetime: timedelta) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "type": token_type,
        "iat": now,
        "exp": now + lifetime,
    }
    if token_type == "refresh":
        # Ensure two refresh tokens issued in the same second are distinct.
        payload["jti"] = secrets.token_urlsafe(16)
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def create_access_token(user_id: int, role: str) -> str:
    return _create_token(user_id, role, "access", timedelta(minutes=settings.access_token_expire_minutes))


def create_refresh_token(user_id: int, role: str) -> str:
    return _create_token(user_id, role, "refresh", timedelta(days=settings.refresh_token_expire_days))


def decode_token(token: str, expected_type: str) -> dict:
    """Decode + validate a JWT. Raises jwt exceptions on any failure."""
    payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
    if payload.get("type") != expected_type:
        raise InvalidTokenError(f"expected {expected_type} token")
    return payload


__all__ = [
    "hash_password",
    "verify_password",
    "fake_verify",
    "generate_opaque_token",
    "hash_token",
    "create_access_token",
    "create_refresh_token",
    "decode_token",
    "ExpiredSignatureError",
    "InvalidTokenError",
]
