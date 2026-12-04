from app.ai.tools.base import Tool, ToolContext
from app.ai.tools.registry import register
from app.services.notifications import notify_handoff


@register
class HandoffToHumanTool(Tool):
    name = "handoff_to_human"
    label = "Human handoff (email)"
    description = (
        "Escalate the conversation to a human by emailing the team a summary. Use when the visitor "
        "explicitly asks for a person, is upset, or the question needs a human decision."
    )
    parameters = {
        "type": "object",
        "properties": {
            "summary": {"type": "string", "description": "What the visitor needs, in one or two sentences"},
            "contact": {"type": "string", "description": "Visitor's email or phone, if known"},
        },
        "required": ["summary"],
    }
    requires_integration = "email"

    def run(self, ctx: ToolContext, summary: str = "", contact: str = "", **_) -> dict:
        notify_handoff(
            ctx.db,
            ctx.chatbot,
            ctx.conversation,
            ctx.integrations,
            summary=summary,
            contact=contact,
        )
        ctx.conversation.meta = {**(ctx.conversation.meta or {}), "handoff": True}
        ctx.db.commit()
        message = "I've notified the team; someone will reach out shortly."
        if not contact:
            message += " Share your email or phone number so they can contact you."
        return {"ok": True, "message": message}
