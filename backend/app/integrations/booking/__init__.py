def booking_details(config: dict) -> dict:
    """Return what the bot should share with a visitor who wants to book.

    Currently link-based (Calendly, Cal.com, ...). A provider with an API can be added here
    to check availability and create the booking directly.
    """
    return {
        "ok": bool(config.get("booking_url")),
        "booking_url": config.get("booking_url", ""),
        "instructions": config.get("instructions", ""),
    }
