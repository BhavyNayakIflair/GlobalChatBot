from app.ai.tools.base import Tool, ToolContext
from app.ai.tools.registry import register
from app.integrations.booking import get_booking_provider
from app.services.notifications import notify_booking_offered


@register
class BookAppointmentTool(Tool):
    name = "book_appointment"
    label = "Appointment booking"
    description = (
        "Check available appointment slots or book a meeting/demo/call, "
        "or share the booking link when no live calendar provider is configured."
    )
    parameters = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["get_link", "list_slots", "book_slot"],
                "description": "Use list_slots to offer up to 3 times, book_slot after visitor confirms, or get_link for link-only mode.",
            },
            "topic": {"type": "string", "description": "What the meeting is about"},
            "start_date": {"type": "string", "description": "ISO start timestamp for availability lookup"},
            "end_date": {"type": "string", "description": "ISO end timestamp for availability lookup"},
            "time_zone": {"type": "string", "description": "IANA timezone, e.g. UTC or America/New_York"},
            "slot_start": {"type": "string", "description": "Selected ISO slot timestamp when booking"},
            "attendee_name": {"type": "string", "description": "Visitor full name"},
            "attendee_email": {"type": "string", "description": "Visitor email address"},
        },
    }
    requires_integration = "booking"

    def run(
        self,
        ctx: ToolContext,
        action: str = "",
        topic: str = "",
        start_date: str = "",
        end_date: str = "",
        time_zone: str = "UTC",
        slot_start: str = "",
        attendee_name: str = "",
        attendee_email: str = "",
        **_,
    ) -> dict:
        config = ctx.integration("booking").config or {}
        provider = get_booking_provider(config)

        effective_action = (action or "").strip().lower()
        if not effective_action:
            if slot_start and attendee_email:
                effective_action = "book_slot"
            elif provider.name == "calcom":
                effective_action = "list_slots"
            else:
                effective_action = "get_link"

        if effective_action == "book_slot":
            result = provider.create_booking(
                slot_start=slot_start,
                attendee_name=attendee_name,
                attendee_email=attendee_email,
                time_zone=time_zone,
                topic=topic,
            )
            if result.get("ok"):
                notify_booking_offered(
                    ctx.db,
                    ctx.chatbot,
                    ctx.conversation,
                    ctx.integrations,
                    booking_url=config.get("booking_url", ""),
                    topic=topic or f"Booked {slot_start}",
                )
                ctx.db.commit()
            return result

        details = provider.list_slots(start_date=start_date, end_date=end_date, time_zone=time_zone)
        if details.get("ok") and details.get("booking_url") and provider.name == "link":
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
