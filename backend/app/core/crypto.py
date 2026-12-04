"""Fernet encryption helpers for integration secrets at rest with key rotation support."""

import base64
import hashlib
import json
import logging
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import settings

logger = logging.getLogger(__name__)

ENC_PREFIX = "enc:v1:"


def _dev_fallback_key() -> bytes:
    """Derive a deterministic Fernet key from SECRET_KEY for local development/tests only."""
    digest = hashlib.sha256(f"gcb-integration-key:{settings.secret_key}".encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _get_cipher() -> MultiFernet:
    raw_keys = [k.strip() for k in (settings.integration_encryption_key or "").split(",") if k.strip()]
    if not raw_keys:
        if settings.app_env != "development":
            raise RuntimeError("INTEGRATION_ENCRYPTION_KEY is required in production.")
        raw_keys = [_dev_fallback_key().decode("ascii")]
    fernets = [Fernet(k.encode("ascii")) for k in raw_keys]
    return MultiFernet(fernets)


def is_encrypted(value: Any) -> bool:
    return isinstance(value, str) and value.startswith(ENC_PREFIX)


def encrypt_secret(value: Any) -> Any:
    """Encrypt a plaintext secret (str or JSON-serializable dict). Empty values are left empty."""
    if value in (None, "", {}):
        return value
    if is_encrypted(value):
        return value
    plaintext = json.dumps(value) if not isinstance(value, str) else value
    token = _get_cipher().encrypt(plaintext.encode("utf-8")).decode("ascii")
    return f"{ENC_PREFIX}{token}"


def decrypt_secret(value: Any, *, parse_json: bool = False) -> Any:
    """Decrypt a secret value if prefixed with ENC_PREFIX; pass through legacy plaintext values."""
    if value in (None, ""):
        return {} if parse_json else value
    if not is_encrypted(value):
        if parse_json and isinstance(value, str):
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return {}
        return value
    token = value[len(ENC_PREFIX) :].encode("ascii")
    try:
        raw = _get_cipher().decrypt(token).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Failed to decrypt integration secret; check INTEGRATION_ENCRYPTION_KEY.") from exc
    if parse_json:
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw
    return raw


def rotate_secret(value: Any) -> Any:
    """Re-encrypt an existing secret under the current primary Fernet key."""
    if value in (None, "", {}):
        return value
    if not is_encrypted(value):
        return encrypt_secret(value)
    token = value[len(ENC_PREFIX) :].encode("ascii")
    rotated = _get_cipher().rotate(token).decode("ascii")
    return f"{ENC_PREFIX}{rotated}"
