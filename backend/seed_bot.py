import sys
import os

# Ensure the backend directory is in the python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app.core.database import SessionLocal
from app.models import Chatbot

db = SessionLocal()

try:
    from sqlalchemy import text
    tenant_id = "test-tenant-id"
    
    # Satisfy potential tenant foreign key constraints
    try:
        result = db.execute(text("SELECT id FROM tenants LIMIT 1")).fetchone()
        if result:
            tenant_id = result[0]
            print(f"-> Found existing tenant ID: {tenant_id}")
        else:
            db.execute(text("INSERT INTO tenants (id, name) VALUES ('test-tenant-id', 'Test Tenant') ON CONFLICT DO NOTHING;"))
            db.commit()
            print("-> Inserted mock tenant ID 'test-tenant-id'")
    except Exception:
        pass

    # Build the chatbot row
    test_bot = Chatbot(
        tenant_id=tenant_id,
        name="Local Dev Bot",
        public_key="dev-test-key-67890",
        is_active=True,
        welcome_message="Hello! Local setup works correctly. 🚀",
        allowed_domains=[]
    )
    
    db.add(test_bot)
    db.commit()
    print("\n✅ Success! Use this key in your frontend/widget/.env.local file:")
    print("VITE_BOT_KEY=dev-test-key-67890")

except Exception as e:
    db.rollback()
    print(f"\n❌ Error seeding database: {e}")
finally:
    db.close()
