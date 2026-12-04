from app.ai.tools.base import Tool, ToolContext
from app.ai.tools.registry import register
from app.integrations.booking import booking_details
from app.services.notifications import notify_booking_offered


@register
class BookAppointmentTool(Tool):
    name = "book_appointment"
    label = "Appointment booking"
    description = "Get the link the visitor can use to book a meeting, demo, call or appointment."
    parameters = {
        "type": "object",
        "properties": {"topic": {"type": "string", "description": "What the meeting is about"}},
    }
    requires_integration = "booking"

    def run(self, ctx: ToolContext, topic: str = "", **_) -> dict:
        details = booking_details(ctx.integration("booking").config)
        if details.get("ok") and details.get("booking_url"):
            notify_booking_offered(
                ctx.db,
                ctx.chatbot,
                ctx.conversation,
                ctx.integrations,
                booking_url=details["booking_url"],
                topic=topic,
            )
            ctx.db.commit()
        return details
