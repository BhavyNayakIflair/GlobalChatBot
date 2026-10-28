from app.core.database import SessionLocal
from app.models import Chatbot
db = SessionLocal()

try:
    # 1. Create a dummy chatbot configuration
    test_bot = Chatbot(
        tenant_id="test-tenant-id",  # Ensure this matches an entry in your tenants table if enforced
        name="Local Dev Bot",
        public_key="dev-test-key-67890", # Forcing a manual, readable key for testing
        is_active=True,
        welcome_message="Hello! Local setup works correctly. 🚀",
        allowed_domains=[] # Empty list ensures localhost:5174 is allowed
    )
    
    db.add(test_bot)
    db.commit()
    print("Success! Use this key in your .env.local file:")
    print("VITE_BOT_KEY=dev-test-key-67890")

except Exception as e:
    db.rollback()
    print(f"Error seeding database: {e}")
finally:
    db.close()
