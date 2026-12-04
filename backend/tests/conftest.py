import os
import tempfile

# Must be set before the app is imported: tests run on SQLite with the offline mock LLM.
_db_file = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_db_file}"
os.environ["DEFAULT_LLM_PROVIDER"] = "mock"
os.environ["OPENAI_API_KEY"] = ""
os.environ["EMBEDDING_PROVIDER"] = "hash"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.api.routes.public import limiter  # noqa: E402
from app.core.database import engine  # noqa: E402
from app.core.rate_limit import login_throttle  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    limiter.reset()
    login_throttle.reset()
    yield


@pytest.fixture
def client():
    return TestClient(app)


def register(client, email="owner@example.com", company="Example Inc"):
    res = client.post(
        "/api/auth/register",
        json={"company_name": company, "full_name": "Owner", "email": email, "password": "password123"},
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.fixture
def auth(client):
    return register(client)


@pytest.fixture
def chatbot(client, auth):
    res = client.post(
        "/api/chatbots",
        json={"name": "Support Bot", "enabled_tools": ["capture_lead", "book_appointment"]},
        headers=auth,
    )
    assert res.status_code == 201, res.text
    return res.json()
