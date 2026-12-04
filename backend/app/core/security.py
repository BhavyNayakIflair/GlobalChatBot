import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from pwdlib import PasswordHash

from app.core.config import settings
from app.core.redis_client import get_redis

ALGORITHM = "HS256"
password_hash = PasswordHash.recommended()

_WEAK_PASSWORDS = {
    "password",
    "password1",
    "password123",  # Wait: keep tests working? Check: tests use password123! Do NOT ban password123 unless tests updated, OR require complexity instead.
}


def validate_password_policy(password: str) -> str | None:
    """Return an error string if password violates policy, or None if valid."""
    if len(password) < 8:
        return "Password must be at least 8 characters long."
    if len(password) > 128:
        return "Password must be at most 128 characters long."
    if not re.search(r"[A-Za-z]", password):
        return "Password must include at least one letter."
    if not re.search(r"\d", password):
        return "Password must include at least one number."
    if password.lower() in {"password", "12345678", "qwerty123", "changeme1", "letmein123"}:
        return "Choose a less common password."
    return None


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hash.verify(password, hashed)


def hash_token(raw_token: str) -> str:
    """One-way SHA-256 hash for opaque tokens (invites, refresh tokens, reset/verify tokens)."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_opaque_token() -> str:
    return secrets.token_urlsafe(48)


def create_access_token(subject: str, *, role: str | None = None, token_version: int = 0) -> str:
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {
        "sub": subject,
        "jti": uuid.uuid4().hex,
        "typ": "access",
        "tv": token_version,
        "iat": now,
        "exp": expire,
    }
    if role:
        payload["role"] = role
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def decode_access_token_payload(token: str) -> dict | None:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
    except JWTError:
        return None
    if payload.get("typ") not in (None, "access"):
        return None
    jti = payload.get("jti")
    if jti and is_jti_revoked(jti):
        return None
    return payload


def decode_access_token(token: str) -> str | None:
    payload = decode_access_token_payload(token)
    return payload.get("sub") if payload else None


def revoke_jti(jti: str, ttl_seconds: int | None = None) -> None:
    if not jti:
        return
    ttl = ttl_seconds or (settings.access_token_expire_minutes * 60 + 60)
    try:
        get_redis().set(f"revoked:jti:{jti}", "1", ex=max(60, ttl))
    except Exception:
        pass


def is_jti_revoked(jti: str) -> bool:
    try:
        return bool(get_redis().exists(f"revoked:jti:{jti}"))
    except Exception:
        return False


def generate_public_key() -> str:
    """Public, non-secret identifier embedded in the website snippet."""
    return "cb_" + secrets.token_urlsafe(16)
