"""Create a demo account and chatbot. Safe to run repeatedly.

    python -m scripts.seed
"""

from sqlalchemy import select

from app.ai.knowledge import add_document
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import Chatbot, Integration, Tenant, User

DEMO_EMAIL = "admin@demo.com"
DEMO_PASSWORD = "admin12345"

DEMO_KNOWLEDGE = """Acme Web Studio builds websites, e-commerce stores and mobile apps for small and medium businesses.

Opening hours: Monday to Friday, 9:00 to 18:00 (IST). We are closed on public holidays.

Pricing: a business website starts at $999. E-commerce stores start at $2,499. Mobile apps start at $4,999. Every project includes 3 months of free support.

Delivery time: most websites are delivered in 2 to 4 weeks. E-commerce stores take 4 to 8 weeks.

Contact: email hello@acme.example or call +1 555 0100. Our office is at 42 Main Street, Springfield.

Refund policy: if you are not happy with the first design draft, we refund 100% of the deposit."""


def main() -> None:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if not user:
            tenant = Tenant(name="Demo Company")
            user = User(tenant=tenant, email=DEMO_EMAIL, full_name="Demo Admin", hashed_password=hash_password(DEMO_PASSWORD))
            db.add_all([tenant, user])
            db.commit()

        chatbot = db.scalar(select(Chatbot).where(Chatbot.tenant_id == user.tenant_id))
        if not chatbot:
            chatbot = Chatbot(
                tenant_id=user.tenant_id,
                name="Acme Assistant",
                welcome_message="Hi! 👋 I'm the Acme assistant. Ask me about our services, pricing or opening hours.",
                suggested_questions=["What are your prices?", "When are you open?", "Book a demo"],
                enabled_tools=["capture_lead", "book_appointment", "handoff_to_human"],
            )
            db.add(chatbot)
            db.commit()
            add_document(db, chatbot.id, "Company FAQ", DEMO_KNOWLEDGE)
            db.add(
                Integration(
                    chatbot_id=chatbot.id,
                    type="booking",
                    name="Calendly",
                    config={"booking_url": "https://calendly.com/acme-demo/30min"},
                )
            )
            db.commit()

        base = settings.public_base_url.rstrip("/")
        print(f"Admin login : {DEMO_EMAIL} / {DEMO_PASSWORD}")
        print(f"Chatbot key : {chatbot.public_key}")
        print(f"Demo page   : {base}/demo/{chatbot.public_key}")


if __name__ == "__main__":
    main()
