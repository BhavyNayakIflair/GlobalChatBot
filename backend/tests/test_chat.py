import json
from datetime import datetime, timedelta, timezone

from app.ai.knowledge import chunk_text, html_to_text


def _chat(client, key, message, conversation_id=None, **headers):
    config = client.get(f"/api/public/chatbots/{key}/config", headers=headers)
    if not config.is_success:
        return client.post(
            f"/api/public/chatbots/{key}/chat",
            json={"message": message, "visitor_id": "visitor-1", "conversation_id": conversation_id},
            headers=headers,
        )
    token = config.json()["widget_token"]
    headers["X-Widget-Token"] = token
    return client.post(
        f"/api/public/chatbots/{key}/chat",
        json={"message": message, "visitor_id": "visitor-1", "conversation_id": conversation_id, "page_url": "https://shop.com/p"},
        headers=headers,
    )


def test_widget_config(client, chatbot):
    res = client.get(f"/api/public/chatbots/{chatbot['public_key']}/config")
    assert res.status_code == 200
    assert res.json()["name"] == "Support Bot"
    assert res.json()["widget_token"]
    assert client.get("/api/public/chatbots/cb_nope/config").status_code == 404


def test_widget_chat_requires_valid_token(client, chatbot):
    path = f"/api/public/chatbots/{chatbot['public_key']}/chat"
    body = {"message": "hello", "visitor_id": "token-check"}
    assert client.post(path, json=body).status_code == 401
    token = client.get(f"/api/public/chatbots/{chatbot['public_key']}/config").json()["widget_token"]
    assert client.post(path, json=body, headers={"X-Widget-Token": token}).status_code == 200
    assert client.post(path, json=body, headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert client.post(path, json=body, headers={"X-Widget-Token": "invalid"}).status_code == 401


def test_turnstile_is_required_and_hostname_checked(client, chatbot, monkeypatch):
    from types import SimpleNamespace

    from app.api.routes import public
    from app.core.config import settings

    monkeypatch.setattr(settings, "turnstile_site_key", "site-key")
    monkeypatch.setattr(settings, "turnstile_secret_key", "secret-key")
    result = {"success": True, "hostname": "shop.example"}
    monkeypatch.setattr(
        public.httpx,
        "post",
        lambda *_args, **_kwargs: SimpleNamespace(raise_for_status=lambda: None, json=lambda: result),
    )
    key = chatbot["public_key"]
    config = client.get(
        f"/api/public/chatbots/{key}/config",
        headers={"origin": "https://shop.example"},
    ).json()
    assert config["turnstile_site_key"] == "site-key"
    headers = {"origin": "https://shop.example", "X-Widget-Token": config["widget_token"]}
    body = {"message": "hello", "visitor_id": "turnstile-check"}

    assert client.post(f"/api/public/chatbots/{key}/chat", json=body, headers=headers).status_code == 403
    body["captcha_token"] = "valid-challenge"
    assert client.post(f"/api/public/chatbots/{key}/chat", json=body, headers=headers).status_code == 200

    result["hostname"] = "attacker.example"
    assert client.post(f"/api/public/chatbots/{key}/chat", json=body, headers=headers).status_code == 403


def test_chat_uses_knowledge_and_saves_history(client, auth, chatbot):
    client.post(
        f"/api/chatbots/{chatbot['id']}/knowledge/text",
        json={"title": "Hours", "content": "Our store opening hours are Monday to Friday 9am to 6pm."},
        headers=auth,
    )
    res = _chat(client, chatbot["public_key"], "What are your opening hours?")
    assert res.status_code == 200
    body = res.json()
    assert "Monday to Friday" in body["reply"]
    assert body["sources"] == ["Hours"]

    follow_up = _chat(client, chatbot["public_key"], "hello", conversation_id=body["conversation_id"])
    assert follow_up.json()["conversation_id"] == body["conversation_id"]

    detail = client.get(f"/api/conversations/{body['conversation_id']}", headers=auth).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]

    token = client.get(f"/api/public/chatbots/{chatbot['public_key']}/config").json()["widget_token"]
    history = client.get(
        f"/api/public/chatbots/{chatbot['public_key']}/conversations/{body['conversation_id']}",
        params={"visitor_id": "visitor-1"},
        headers={"X-Widget-Token": token},
    )
    assert len(history.json()) == 4


def test_lead_capture_tool(client, auth, chatbot):
    res = _chat(client, chatbot["public_key"], "Please contact me at jane@example.com about a quote")
    assert "team" in res.json()["reply"].lower()

    leads = client.get("/api/leads", headers=auth).json()
    assert len(leads) == 1
    assert leads[0]["email"] == "jane@example.com"
    assert client.get("/api/dashboard/stats", headers=auth).json()["leads"] == 1
    assert "jane@example.com" in client.get("/api/leads/export", headers=auth).text


def test_dashboard_analytics_uses_complete_tenant_counts_and_utc_days(client, auth, chatbot):
    from app.core.database import SessionLocal
    from app.models import Conversation, Lead

    inactive = client.post(
        "/api/chatbots",
        json={"name": "Paused Bot", "is_active": False},
        headers=auth,
    )
    assert inactive.status_code == 201

    other_registration = client.post(
        "/api/auth/register",
        json={
            "company_name": "Other Inc",
            "full_name": "Other Owner",
            "email": "other@example.com",
            "password": "password123",
        },
    )
    assert other_registration.status_code == 201
    other_auth = {"Authorization": f"Bearer {other_registration.json()['access_token']}"}
    other_bot = client.post("/api/chatbots", json={"name": "Other Tenant Bot"}, headers=other_auth)
    assert other_bot.status_code == 201

    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        for index in range(11):
            db.add(
                Conversation(
                    chatbot_id=chatbot["id"],
                    visitor_id=f"visitor-{index}",
                    created_at=now - timedelta(minutes=index),
                )
            )
        db.add(
            Conversation(
                chatbot_id=chatbot["id"],
                visitor_id="visitor-yesterday",
                created_at=now - timedelta(days=1, hours=1),
            )
        )
        db.add(
            Lead(chatbot_id=chatbot["id"], name="Today lead", created_at=now - timedelta(minutes=5))
        )
        db.add(
            Lead(chatbot_id=chatbot["id"], name="Yesterday lead", created_at=now - timedelta(days=1, hours=1))
        )
        db.add(
            Conversation(
                chatbot_id=other_bot.json()["id"],
                visitor_id="other-tenant-visitor",
                created_at=now - timedelta(minutes=1),
            )
        )
        db.commit()

    stats = client.get("/api/dashboard/stats", headers=auth)
    assert stats.status_code == 200
    assert stats.json() == {
        "chatbots": 2,
        "active_chatbots": 1,
        "conversations": 12,
        "messages": 0,
        "leads": 2,
        "integration_calls": 0,
        "crm_types": [],
        "integration_types": [],
    }

    response = client.get("/api/dashboard/analytics?days=7", headers=auth)
    assert response.status_code == 200
    analytics = response.json()
    assert analytics["days"] == 7
    assert len(analytics["daily"]) == 7
    assert analytics["daily"][-1]["date"] == analytics["end_date"]
    assert analytics["total_conversations"] == 12
    assert analytics["total_leads"] == 2
    assert sum(day["conversations"] for day in analytics["daily"]) == 12
    assert sum(day["leads"] for day in analytics["daily"]) == 2
    assert analytics["daily"][-1]["conversations"] == 11
    assert analytics["daily"][-1]["leads"] == 1
    assert client.get("/api/dashboard/analytics?days=14", headers=auth).status_code == 422


def test_booking_tool_requires_integration(client, auth, chatbot):
    key = chatbot["public_key"]
    # Without the booking integration the tool is hidden, so the bot just answers.
    assert "calendly" not in _chat(client, key, "Can I book a demo?").json()["reply"]

    client.post(
        f"/api/chatbots/{chatbot['id']}/integrations",
        json={"type": "booking", "config": {"booking_url": "https://calendly.com/acme"}},
        headers=auth,
    )
    assert "https://calendly.com/acme" in _chat(client, key, "Can I book a demo?").json()["reply"]


def test_streaming(client, chatbot):
    token = client.get(f"/api/public/chatbots/{chatbot['public_key']}/config").json()["widget_token"]
    with client.stream(
        "POST",
        f"/api/public/chatbots/{chatbot['public_key']}/chat/stream",
        json={"message": "hi", "visitor_id": "v"},
        headers={"X-Widget-Token": token},
    ) as res:
        events = [json.loads(line[6:]) for line in res.iter_lines() if line.startswith("data: ")]
    assert events[0]["type"] == "start"
    assert events[-1]["type"] == "done"
    assert "".join(e["text"] for e in events if e["type"] == "delta").startswith("Hello")


def test_streaming_empty_model_reply_is_not_blank(client, chatbot, monkeypatch):
    class EmptyProvider:
        async def astream(self, *args, **kwargs):
            if False:
                yield None

    monkeypatch.setattr("app.ai.engine.get_provider", lambda *_args, **_kwargs: EmptyProvider())

    token = client.get(f"/api/public/chatbots/{chatbot['public_key']}/config").json()["widget_token"]
    with client.stream(
        "POST",
        f"/api/public/chatbots/{chatbot['public_key']}/chat/stream",
        json={"message": "hi", "visitor_id": "empty-provider"},
        headers={"X-Widget-Token": token},
    ) as res:
        events = [json.loads(line[6:]) for line in res.iter_lines() if line.startswith("data: ")]

    deltas = [event["text"] for event in events if event["type"] == "delta"]
    assert deltas and "".join(deltas).strip()
    assert "empty reply" in "".join(deltas)
    assert events[-1]["type"] == "done"


def test_domain_allow_list(client, auth, chatbot):
    client.patch(f"/api/chatbots/{chatbot['id']}", json={"allowed_domains": ["shop.com"]}, headers=auth)
    key = chatbot["public_key"]
    assert _chat(client, key, "hi", origin="https://shop.com").status_code == 200
    assert _chat(client, key, "hi", origin="https://www.shop.com").status_code == 200
    assert _chat(client, key, "hi", origin="https://evil.com").status_code == 403


def test_empty_domain_allow_list_is_denied_outside_development(client, chatbot, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "app_env", "production")
    response = client.get(
        f"/api/public/chatbots/{chatbot['public_key']}/config",
        headers={"origin": "https://shop.example"},
    )
    assert response.status_code == 403


def test_per_chatbot_quota_returns_polite_http_429(client, chatbot, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "chatbot_daily_message_quota", 1)
    key = chatbot["public_key"]
    first = _chat(client, key, "hello quota")
    assert first.status_code == 200

    token = client.get(f"/api/public/chatbots/{key}/config").json()["widget_token"]
    response = client.post(
        f"/api/public/chatbots/{key}/chat/stream",
        json={"message": "second message", "visitor_id": "quota-visitor"},
        headers={"X-Widget-Token": token},
    )
    assert response.status_code == 429
    assert "daily message limit" in response.json()["detail"]


def test_inactive_bot_and_validation(client, auth, chatbot):
    key = chatbot["public_key"]
    assert _chat(client, key, "x" * 5000).status_code == 422
    client.patch(f"/api/chatbots/{chatbot['id']}", json={"is_active": False}, headers=auth)
    assert _chat(client, key, "hi").status_code == 404


def test_rate_limit(client, chatbot, monkeypatch):
    from app.api.routes.public import limiter

    monkeypatch.setattr(limiter, "limit", 2)
    key = chatbot["public_key"]
    assert _chat(client, key, "hi").status_code == 200
    assert _chat(client, key, "hi").status_code == 200
    assert _chat(client, key, "hi").status_code == 429


def test_chunking_and_html():
    chunks = chunk_text("a" * 2000)
    assert len(chunks) >= 3 and all(len(c) <= 900 for c in chunks)
    title, text = html_to_text("<html><title>T</title><script>x()</script><p>Hello</p><p>World</p></html>")
    assert title == "T" and "Hello" in text and "x()" not in text


def test_retrieval_matches_word_variants(client, auth, chatbot):
    client.post(
        f"/api/chatbots/{chatbot['id']}/knowledge/text",
        json={"title": "Pricing", "content": "Pricing: websites start at $999."},
        headers=auth,
    )
    assert _chat(client, chatbot["public_key"], "What are your prices?").json()["sources"] == ["Pricing"]
