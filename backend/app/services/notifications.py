import logging
import threading
from typing import TYPE_CHECKING

from app.core.jobs import enqueue_job
from app.integrations.crm import push_lead
from app.integrations.email import send_email
from app.models import Chatbot, Integration, IntegrationCall, Lead

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def run_in_background(fn, *args) -> None:
    """Fire-and-forget fallback thread."""
    threading.Thread(target=fn, args=args, daemon=True).start()


def lead_payload(chatbot: Chatbot, lead: Lead) -> dict:
    return {
        "event": "lead.created",
        "chatbot": {"id": chatbot.id, "name": chatbot.name},
        "lead": {
            "id": lead.id,
            "name": lead.name,
            "email": lead.email,
            "phone": lead.phone,
            "note": lead.note,
            "conversation_id": lead.conversation_id,
            "data": lead.data,
            "created_at": lead.created_at.isoformat() if lead.created_at else None,
        },
    }


def notify_new_lead(
    chatbot: Chatbot, lead: Lead, integrations: list[Integration], db: "Session | None" = None
) -> None:
    payload = lead_payload(chatbot, lead)
    for integration in integrations:
        if not integration.is_enabled:
            continue
        config = dict(integration.config or {})
        if integration.type == "crm_webhook":
            if db:
                enqueue_job(
                    db,
                    job_type="crm_webhook",
                    payload={"config": config, "payload": payload, "conversation_id": lead.conversation_id,
                             "integration_id": integration.id, "integration_name": integration.name,
                             "crm_type": config.get("crm_type", "")},
                    tenant_id=chatbot.tenant_id,
                    chatbot_id=chatbot.id,
                    max_retries=3,
                )
                if lead.conversation_id:
                    db.add(IntegrationCall(chatbot_id=chatbot.id, conversation_id=lead.conversation_id,
                        integration_id=integration.id, integration_type=integration.type,
                        integration_name=integration.name or integration.type, crm_type=config.get("crm_type", ""),
                        api_name="crm_webhook", status="queued", request_meta={"event": "lead.created"}))
                    db.commit()
            else:
                run_in_background(push_lead, config, payload)
        elif integration.type == "email" and config.get("notify_on_lead", True):
            body = "\n".join(f"{k.title()}: {v}" for k, v in payload["lead"].items() if v)
            subject = f"[{chatbot.name}] New lead"
            if db:
                enqueue_job(
                    db,
                    job_type="email_notification",
                    payload={"config": config, "subject": subject, "body": body},
                    tenant_id=chatbot.tenant_id,
                    chatbot_id=chatbot.id,
                    max_retries=3,
                )
                if lead.conversation_id:
                    db.add(IntegrationCall(chatbot_id=chatbot.id, conversation_id=lead.conversation_id,
                        integration_id=integration.id, integration_type=integration.type,
                        integration_name=integration.name or integration.type, api_name="email_notification",
                        status="queued", request_meta={"event": "lead.created"}))
                    db.commit()
            else:
                run_in_background(send_email, config, subject, body)
