"""Utilities for short‑lived signed tokens used by the public widget.
These tokens are JWTs signed with the same secret_key used for auth tokens.
They embed the chatbot's public_key and expire after a few minutes.
"""

from datetime import datetime, timedelta, timezone
from jose import jwt, JWTError
from app.core.config import settings

ALGORITHM = "HS256"
TOKEN_TTL_SECONDS = 300  # 5 minutes


def generate_widget_token(bot_key: str) -> str:
    """Create a JWT that contains the chatbot public_key.
    The token is valid for TOKEN_TTL_SECONDS seconds.
    """
    payload = {
        "sub": bot_key,
        "exp": datetime.now(timezone.utc) + timedelta(seconds=TOKEN_TTL_SECONDS),
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def verify_widget_token(token: str) -> str | None:
    """Validate a widget token and return the embedded public_key.
    Returns ``None`` if verification fails or token is expired.
    """
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
        return payload.get("sub")
    except JWTError:
        return None
