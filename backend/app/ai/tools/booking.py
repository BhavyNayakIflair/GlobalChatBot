from app.ai.tools.base import Tool, ToolContext
from app.ai.tools.registry import register
from app.integrations.booking import booking_details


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

    def run(self, ctx: ToolContext, **_) -> dict:
        return booking_details(ctx.integration("booking").config)
