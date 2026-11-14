from app.ai.tools.base import Tool, ToolContext
from app.ai.tools.registry import register
from app.models import Lead
from app.services.notifications import notify_new_lead


@register
class CaptureLeadTool(Tool):
    name = "capture_lead"
    label = "Lead capture"
    description = (
        "Save the visitor's contact details so the team can follow up. Use when the visitor shares an "
        "email or phone number, asks to be contacted, or wants a quote. Ask for missing details first."
    )
    parameters = {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Visitor's name"},
            "email": {"type": "string", "description": "Visitor's email address"},
            "phone": {"type": "string", "description": "Visitor's phone number"},
            "note": {"type": "string", "description": "Short summary of what the visitor needs"},
        },
    }

    def run(self, ctx: ToolContext, name: str = "", email: str = "", phone: str = "", note: str = "", **_) -> dict:
        if not (email or phone):
            return {"ok": False, "error": "Ask the visitor for an email address or phone number."}
        lead = Lead(
            chatbot_id=ctx.chatbot.id,
            conversation_id=ctx.conversation.id,
            name=name[:200],
            email=email[:255],
            phone=phone[:50],
            note=note,
            data={"page_url": ctx.conversation.page_url},
        )
        ctx.db.add(lead)
        ctx.db.commit()
        notify_new_lead(ctx.chatbot, lead, ctx.integrations, db=ctx.db)
        return {"ok": True, "message": "Thanks! I've passed your details to the team and they'll be in touch soon."}
