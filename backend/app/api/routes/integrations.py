import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select

from app.api.deps import DB, OwnedChatbot, require_role
from app.core.safe_http import UnsafeURLError, validate_outbound_url
from app.integrations import (
    INTEGRATION_TYPES,
    decrypt_integration_config,
    encrypt_integration_config,
    mask_config,
    merge_config,
)
from app.integrations.crm import deliver_webhook
from app.integrations.custom_api import call_api_detailed
from app.integrations.delivery import DeliveryResult, build_webhook_envelope
from app.integrations.email import send_email_detailed
from app.models import Integration, IntegrationCall, User
from app.schemas import IntegrationCreate, IntegrationOut, IntegrationTestResponse, IntegrationUpdate
from app.services.audit import record_audit_event

router = APIRouter(tags=["integrations"])


def _out(integration: Integration) -> IntegrationOut:
    out = IntegrationOut.model_validate(integration)
    out.config = mask_config(integration.type, integration.config or {})
    return out


def _validate(type_: str, config: dict) -> None:
    spec = INTEGRATION_TYPES.get(type_)
    if not spec:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown integration type '{type_}'")
    missing = [f["label"] for f in spec["fields"] if f.get("required") and not config.get(f["key"])]
    if missing:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Missing: {', '.join(missing)}")


def _get(db, chatbot, integration_id) -> Integration:
    integration = db.get(Integration, integration_id)
    if not integration or integration.chatbot_id != chatbot.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Integration not found")
    return integration


@router.get("/integrations/types")
def integration_types(user: User = Depends(require_role("owner", "admin", "member"))):
    return INTEGRATION_TYPES


@router.get("/chatbots/{chatbot_id}/integrations", response_model=list[IntegrationOut])
def list_integrations(
    chatbot: OwnedChatbot,
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    rows = db.scalars(
        select(Integration)
        .where(Integration.chatbot_id == chatbot.id)
        .order_by(Integration.created_at)
        .limit(limit)
        .offset(offset)
    ).all()
    return [_out(i) for i in rows]


@router.post("/chatbots/{chatbot_id}/integrations", response_model=IntegrationOut, status_code=201)
def create_integration(
    body: IntegrationCreate,
    chatbot: OwnedChatbot,
    request: Request,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    _validate(body.type, body.config)
    encrypted = encrypt_integration_config(body.type, body.config)
    integration = Integration(
        chatbot_id=chatbot.id,
        type=body.type,
        name=body.name or INTEGRATION_TYPES[body.type]["label"],
        config=encrypted,
        is_enabled=body.is_enabled,
    )
    db.add(integration)
    db.flush()
    record_audit_event(
        db,
        tenant_id=user.tenant_id,
        actor=user,
        action="integration.created",
        target_type="integration",
        target_id=integration.id,
        request=request,
        meta={"type": body.type, "chatbot_id": chatbot.id},
    )
    db.commit()
    db.refresh(integration)
    return _out(integration)


@router.patch("/chatbots/{chatbot_id}/integrations/{integration_id}", response_model=IntegrationOut)
def update_integration(
    integration_id: str,
    body: IntegrationUpdate,
    chatbot: OwnedChatbot,
    request: Request,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    integration = _get(db, chatbot, integration_id)
    if body.config is not None:
        merged = merge_config(integration.type, integration.config or {}, body.config)
        _validate(integration.type, merged)
        integration.config = encrypt_integration_config(integration.type, merged)
    if body.name is not None:
        integration.name = body.name
    if body.is_enabled is not None:
        integration.is_enabled = body.is_enabled
    record_audit_event(
        db,
        tenant_id=user.tenant_id,
        actor=user,
        action="integration.updated",
        target_type="integration",
        target_id=integration.id,
        request=request,
        meta={"type": integration.type, "is_enabled": integration.is_enabled},
    )
    db.commit()
    db.refresh(integration)
    return _out(integration)


@router.delete("/chatbots/{chatbot_id}/integrations/{integration_id}", status_code=204)
def delete_integration(
    integration_id: str,
    chatbot: OwnedChatbot,
    request: Request,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    integration = _get(db, chatbot, integration_id)
    record_audit_event(
        db,
        tenant_id=user.tenant_id,
        actor=user,
        action="integration.deleted",
        target_type="integration",
        target_id=integration.id,
        request=request,
        meta={"type": integration.type},
    )
    db.delete(integration)
    db.commit()


@router.post(
    "/chatbots/{chatbot_id}/integrations/{integration_id}/test",
    response_model=IntegrationTestResponse,
)
def test_integration(
    integration_id: str,
    chatbot: OwnedChatbot,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    """Send a clearly marked sample payload or test email for this integration and record the result."""
    integration = _get(db, chatbot, integration_id)
    config = decrypt_integration_config(integration.type, integration.config or {})

    if integration.type == "crm_webhook":
        event_id = f"evt_test_{uuid.uuid4().hex[:12]}"
        sample_lead = {
            "id": "lead_test_sample",
            "name": "Test Visitor",
            "email": "test@example.com",
            "phone": "+1-555-0100",
            "note": "Sample integration test payload from Global Chatbot",
            "conversation_id": None,
            "data": {"test": True},
        }
        envelope = build_webhook_envelope(
            event="integration.test",
            chatbot_id=chatbot.id,
            chatbot_name=chatbot.name,
            event_id=event_id,
            idempotency_key=f"integration.test:{integration.id}:{event_id}",
            data={"test": True, "lead": sample_lead},
            extra={"test": True, "lead": sample_lead},
        )
        result = deliver_webhook(config, envelope)
    elif integration.type == "email":
        subject = f"[{chatbot.name}] Integration test"
        body = (
            f"This is a test email from chatbot '{chatbot.name}' "
            f"for integration '{integration.name or integration.type}'.\n"
            "If you received this message, your SMTP settings are working."
        )
        result = send_email_detailed(config, subject, body)
    elif integration.type == "custom_api":
        result = call_api_detailed(config, {"query": "integration_test"})
    elif integration.type == "booking":
        url = (config.get("booking_url") or "").strip()
        started = time.monotonic()
        try:
            validate_outbound_url(url)
            result = DeliveryResult(
                ok=True,
                status_code=200,
                latency_ms=int((time.monotonic() - started) * 1000),
                response_preview="Booking URL format and outbound policy check passed",
            )
        except UnsafeURLError as exc:
            result = DeliveryResult(
                ok=False,
                latency_ms=int((time.monotonic() - started) * 1000),
                error_code="blocked_host",
                error_message=f"blocked: {exc}",
            )
    else:
        result = DeliveryResult(ok=False, error_code="unsupported", error_message="Test not supported for this type")

    call = IntegrationCall(
        chatbot_id=chatbot.id,
        conversation_id=None,
        integration_id=integration.id,
        integration_type=integration.type,
        integration_name=integration.name or integration.type,
        crm_type=config.get("crm_type", ""),
        api_name="integration.test",
        status="success" if result.ok else "failed",
        status_code=result.status_code,
        latency_ms=result.latency_ms,
        error_code=result.error_code,
        request_meta={"event": "integration.test"},
        response_meta={"preview": result.response_preview} if result.response_preview else {},
        error_message=result.error_message,
    )
    db.add(call)
    db.commit()

    return IntegrationTestResponse(
        ok=result.ok,
        status_code=result.status_code,
        latency_ms=result.latency_ms,
        error_code=result.error_code,
        error_message=result.error_message,
        response_preview=result.response_preview,
    )
