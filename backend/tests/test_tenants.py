from tests.conftest import register


def test_register_login_me(client):
    headers = register(client, email="a@example.com", company="A Corp")
    me = client.get("/api/auth/me", headers=headers).json()
    assert me["email"] == "a@example.com"
    assert me["tenant_name"] == "A Corp"

    res = client.post("/api/auth/login", json={"email": "a@example.com", "password": "password123"})
    assert res.status_code == 200
    assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "wrong-pass"}).status_code == 401


def test_duplicate_email_rejected(client):
    register(client, email="dup@example.com")
    res = client.post(
        "/api/auth/register",
        json={"company_name": "X", "email": "dup@example.com", "password": "password123"},
    )
    assert res.status_code == 409


def test_requires_auth(client):
    assert client.get("/api/chatbots").status_code == 401


def test_tenants_are_isolated(client):
    a = register(client, email="a@example.com", company="A")
    b = register(client, email="b@example.com", company="B")
    bot = client.post("/api/chatbots", json={"name": "A bot"}, headers=a).json()

    assert client.get("/api/chatbots", headers=b).json() == []
    assert client.get(f"/api/chatbots/{bot['id']}", headers=b).status_code == 404
    assert client.patch(f"/api/chatbots/{bot['id']}", json={"name": "x"}, headers=b).status_code == 404
    assert client.get("/api/conversations", headers=b, params={"chatbot_id": bot["id"]}).status_code == 404
