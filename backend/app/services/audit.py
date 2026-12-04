"""Security audit logging for sensitive workspace and account events."""

from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.models.auth import AuditLog
from app.models.tenant import User

_SENSITIVE_KEYS = {"password", "secret", "token", "auth_token", "smtp_password", "headers", "hashed_password"}


def _sanitize_meta(meta: dict[str, Any] | None) -> dict[str, Any]:
    if not meta:
        return {}
    clean: dict[str, Any] = {}
    for k, v in meta.items():
        if str(k).lower() in _SENSITIVE_KEYS:
            clean[k] = "[redacted]"
        elif isinstance(v, dict):
            clean[k] = _sanitize_meta(v)
        else:
            clean[k] = v
    return clean


def record_audit_event(
    db: Session,
    *,
    tenant_id: str,
    action: str,
    actor: User | None = None,
    actor_email: str = "",
    target_type: str = "",
    target_id: str = "",
    request: Request | None = None,
    ip_address: str = "",
    meta: dict[str, Any] | None = None,
    commit: bool = False,
) -> AuditLog:
    ip = ip_address
    if not ip and request is not None and request.client:
        ip = request.client.host or ""
    entry = AuditLog(
        tenant_id=tenant_id,
        actor_user_id=actor.id if actor else None,
        actor_email=(actor.email if actor else actor_email) or "",
        action=action,
        target_type=target_type,
        target_id=target_id or "",
        ip_address=ip[:64],
        meta=_sanitize_meta(meta),
    )
    db.add(entry)
    if commit:
        db.commit()
    return entry
