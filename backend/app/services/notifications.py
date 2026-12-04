"""Event emission and background job scheduling for webhooks and email notifications.

Secrets are NEVER copied into job payloads: jobs carry only `integration_id`, and
the worker loads and decrypts the Integration config at execution time.
"""

import hashlib
import logging
import uuid
from typing import TYPE_CHECKING, Any

from app.core.jobs import enqueue_job
from app.integrations import subscribed_events
from app.integrations.delivery import build_webhook_envelope
from app.models import Chatbot, Conversation, Integration, IntegrationCall, Lead, Message

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def _idempotency_key(integration_id: str, event: str, entity_id: str) -> str:
    digest = hashlib.sha256(f"{integration_id}:{event}:{entity_id}".encode("utf-8")).hexdigest()
    return f"{event}:{digest[:24]}"


def lead_payload(chatbot: Chatbot, lead: Lead, *, event_id: str | None = None, idempotency_key: str | None = None) -> dict[str, Any]:
    lead_data = {
        "id": lead.id,
        "name": lead.name,
        "email": lead.email,
        "phone": lead.phone,
        "note": lead.note,
        "conversation_id": lead.conversation_id,
        "data": lead.data,
        "created_at": lead.created_at.isoformat() if lead.created_at else None,
    }
    return build_webhook_envelope(
        event="lead.created",
        chatbot_id=chatbot.id,
        chatbot_name=chatbot.name,
        event_id=event_id or f"evt_{uuid.uuid4().hex}",
        idempotency_key=idempotency_key or f"lead.created:{lead.id}",
        data={"lead": lead_data},
        extra={"lead": lead_data},
    )


def dispatch_webhook_event(
    db: "Session",
    chatbot: Chatbot,
    integrations: list[Integration],
    *,
    event: str,
    entity_id: str,
    data: dict[str, Any],
    conversation_id: str | None = None,
    extra: dict[str, Any] | None = None,
) -> int:
    """Enqueue webhook jobs for every enabled crm_webhook integration subscribed to `event`."""
    enqueued = 0
    for integration in integrations:
        if not integration.is_enabled or integration.type != "crm_webhook":
            continue
        config = integration.config or {}
        if event not in subscribed_events(config):
            continue

        event_id = f"evt_{uuid.uuid4().hex}"
        idem_key = _idempotency_key(integration.id, event, entity_id)
        envelope = build_webhook_envelope(
            event=event,
            chatbot_id=chatbot.id,
            chatbot_name=chatbot.name,
            data=data,
            event_id=event_id,
            idempotency_key=idem_key,
            extra=extra,
        )
        call = IntegrationCall(
            chatbot_id=chatbot.id,
            conversation_id=conversation_id,
            integration_id=integration.id,
            integration_type=integration.type,
            integration_name=integration.name or integration.type,
            crm_type=config.get("crm_type", ""),
            api_name="crm_webhook",
            status="queued",
            request_meta={"event": event, "event_id": event_id, "idempotency_key": idem_key},
        )
        db.add(call)
        db.flush()

        enqueue_job(
            db,
            job_type="crm_webhook",
            payload={
                "integration_id": integration.id,
                "integration_call_id": call.id,
                "conversation_id": conversation_id,
                "integration_name": integration.name,
                "crm_type": config.get("crm_type", ""),
                "event": event,
                "payload": envelope,
            },
            tenant_id=chatbot.tenant_id,
            chatbot_id=chatbot.id,
            max_retries=3,
        )
        enqueued += 1
    return enqueued


def notify_new_lead(
    chatbot: Chatbot,
    lead: Lead,
    integrations: list[Integration],
    db: "Session | None" = None,
) -> None:
    if db is None:
        logger.warning("notify_new_lead called without DB session; skipping")
        return

    lead_data = lead_payload(chatbot, lead)["lead"]
    dispatch_webhook_event(
        db,
        chatbot,
        integrations,
        event="lead.created",
        entity_id=lead.id,
        data={"lead": lead_data},
        conversation_id=lead.conversation_id,
        extra={"lead": lead_data},
    )

    for integration in integrations:
        if not integration.is_enabled or integration.type != "email":
            continue
        config = integration.config or {}
        if not config.get("notify_on_lead", True):
            continue

        body = "\n".join(f"{k.title()}: {v}" for k, v in lead_data.items() if v)
        subject = f"[{chatbot.name}] New lead"
        call = IntegrationCall(
            chatbot_id=chatbot.id,
            conversation_id=lead.conversation_id,
            integration_id=integration.id,
            integration_type=integration.type,
            integration_name=integration.name or integration.type,
            api_name="email_notification",
            status="queued",
            request_meta={"event": "lead.created"},
        )
        db.add(call)
        db.flush()

        enqueue_job(
            db,
            job_type="email_notification",
            payload={
                "integration_id": integration.id,
                "integration_call_id": call.id,
                "conversation_id": lead.conversation_id,
                "subject": subject,
                "body": body,
            },
            tenant_id=chatbot.tenant_id,
            chatbot_id=chatbot.id,
            max_retries=3,
        )


def notify_handoff(
    db: "Session",
    chatbot: Chatbot,
    conversation: Conversation,
    integrations: list[Integration],
    *,
    summary: str,
    contact: str = "",
) -> None:
    """Queue email + webhook notifications for human handoff without copying secrets into job payloads."""
    dispatch_webhook_event(
        db,
        chatbot,
        integrations,
        event="handoff.requested",
        entity_id=f"{conversation.id}:handoff",
        conversation_id=conversation.id,
        data={
            "conversation_id": conversation.id,
            "visitor_id": conversation.visitor_id,
            "page_url": conversation.page_url,
            "summary": summary,
            "contact": contact,
        },
    )

    for integration in integrations:
        if not integration.is_enabled or integration.type != "email":
            continue
        body = (
            f"A visitor asked to talk to a human on chatbot '{chatbot.name}'.\n\n"
            f"Summary: {summary}\nContact: {contact or 'not provided'}\n"
            f"Page: {conversation.page_url}\nConversation ID: {conversation.id}\n"
        )
        subject = f"[{chatbot.name}] Human handoff requested"
        call = IntegrationCall(
            chatbot_id=chatbot.id,
            conversation_id=conversation.id,
            integration_id=integration.id,
            integration_type=integration.type,
            integration_name=integration.name or integration.type,
            api_name="email_notification",
            status="queued",
            request_meta={"event": "handoff.requested"},
        )
        db.add(call)
        db.flush()

        enqueue_job(
            db,
            job_type="email_notification",
            payload={
                "integration_id": integration.id,
                "integration_call_id": call.id,
                "conversation_id": conversation.id,
                "subject": subject,
                "body": body,
            },
            tenant_id=chatbot.tenant_id,
            chatbot_id=chatbot.id,
            max_retries=3,
        )


def notify_conversation_started(db: "Session", chatbot: Chatbot, conversation: Conversation) -> None:
    integrations = list(db.scalars(
        __import__("sqlalchemy").select(Integration).where(Integration.chatbot_id == chatbot.id)
    ).all())
    if not integrations:
        return
    dispatch_webhook_event(
        db,
        chatbot,
        integrations,
        event="conversation.started",
        entity_id=conversation.id,
        conversation_id=conversation.id,
        data={
            "conversation_id": conversation.id,
            "visitor_id": conversation.visitor_id,
            "page_url": conversation.page_url,
        },
    )


def notify_booking_offered(
    db: "Session",
    chatbot: Chatbot,
    conversation: Conversation,
    integrations: list[Integration],
    *,
    booking_url: str,
    topic: str = "",
) -> None:
    dispatch_webhook_event(
        db,
        chatbot,
        integrations,
        event="booking.offered",
        entity_id=f"{conversation.id}:{booking_url}",
        conversation_id=conversation.id,
        data={
            "conversation_id": conversation.id,
            "visitor_id": conversation.visitor_id,
            "booking_url": booking_url,
            "topic": topic,
        },
    )


def notify_message_created(
    db: "Session",
    chatbot: Chatbot,
    conversation: Conversation,
    integrations: list[Integration],
    message: Message,
) -> None:
    dispatch_webhook_event(
        db,
        chatbot,
        integrations,
        event="message.created",
        entity_id=message.id,
        conversation_id=conversation.id,
        data={
            "conversation_id": conversation.id,
            "message_id": message.id,
            "role": message.role,
            "content": message.content,
        },
    )
