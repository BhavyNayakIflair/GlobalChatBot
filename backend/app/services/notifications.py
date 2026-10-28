import logging
import threading

from app.integrations.crm import push_lead
from app.integrations.email import send_email
from app.models import Chatbot, Integration, Lead

logger = logging.getLogger(__name__)


def run_in_background(fn, *args) -> None:
    """Fire-and-forget so slow SMTP/webhooks never delay the chat reply. Use a task queue at scale."""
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


def notify_new_lead(chatbot: Chatbot, lead: Lead, integrations: list[Integration]) -> None:
    payload = lead_payload(chatbot, lead)
    for integration in integrations:
        if not integration.is_enabled:
            continue
        config = dict(integration.config or {})
        if integration.type == "crm_webhook":
            run_in_background(push_lead, config, payload)
        elif integration.type == "email" and config.get("notify_on_lead", True):
            body = "\n".join(f"{k.title()}: {v}" for k, v in payload["lead"].items() if v)
            run_in_background(send_email, config, f"[{chatbot.name}] New lead", body)
