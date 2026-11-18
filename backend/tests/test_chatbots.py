def test_crud(client, auth, chatbot):
    assert chatbot["public_key"].startswith("cb_")
    assert chatbot["theme"]["primary_color"]

    res = client.patch(
        f"/api/chatbots/{chatbot['id']}",
        json={"name": "Renamed", "allowed_domains": ["https://www.Shop.com/about"], "theme": {"primary_color": "#000"}},
        headers=auth,
    )
    body = res.json()
    assert body["name"] == "Renamed"
    assert body["allowed_domains"] == ["www.shop.com"]
    assert body["theme"]["primary_color"] == "#000"
    assert body["theme"]["position"] == "right"  # defaults kept

    embed = client.get(f"/api/chatbots/{chatbot['id']}/embed", headers=auth).json()
    assert chatbot["public_key"] in embed["snippet"]
    assert "/widget/chatbot-widget.js?v=" in embed["snippet"]

    rotated = client.post(f"/api/chatbots/{chatbot['id']}/rotate-key", headers=auth).json()
    assert rotated["public_key"] != chatbot["public_key"]

    assert client.delete(f"/api/chatbots/{chatbot['id']}", headers=auth).status_code == 204
    assert client.get("/api/chatbots", headers=auth).json() == []


def test_demo_uses_versioned_widget_bundle_and_is_not_cached(client, chatbot):
    response = client.get(f"/demo/{chatbot['public_key']}")
    assert response.status_code == 200
    assert "/widget/chatbot-widget.js?v=" in response.text
    assert response.headers["cache-control"] == "no-store"


def test_options(client, auth):
    options = client.get("/api/chatbots/options", headers=auth).json()
    assert "mock" in options["providers"]
    assert {t["name"] for t in options["tools"]} >= {"capture_lead", "book_appointment", "handoff_to_human"}


def test_knowledge_base(client, auth, chatbot):
    base = f"/api/chatbots/{chatbot['id']}/knowledge"
    doc = client.post(base + "/text", json={"title": "FAQ", "content": "We are open 9 to 5.\n\nShipping is free."}, headers=auth)
    assert doc.status_code == 201
    assert doc.json()["chunk_count"] == 1

    upload = client.post(base + "/file", files={"file": ("notes.md", b"# Notes\n\nReturns within 30 days.")}, headers=auth)
    assert upload.status_code == 201

    assert client.post(base + "/file", files={"file": ("x.exe", b"bin")}, headers=auth).status_code == 400
    assert len(client.get(base, headers=auth).json()) == 2

    assert client.delete(f"{base}/{doc.json()['id']}", headers=auth).status_code == 204
    assert len(client.get(base, headers=auth).json()) == 1


def test_integrations_mask_secrets(client, auth, chatbot):
    base = f"/api/chatbots/{chatbot['id']}/integrations"
    assert "crm_webhook" in client.get("/api/integrations/types", headers=auth).json()

    missing = client.post(base, json={"type": "crm_webhook", "config": {}}, headers=auth)
    assert missing.status_code == 422

    created = client.post(
        base, json={"type": "crm_webhook", "config": {"url": "https://hooks.example/x", "secret": "s3cret"}}, headers=auth
    ).json()
    assert created["config"]["secret"] != "s3cret"

    # Sending the mask back keeps the stored secret
    updated = client.patch(f"{base}/{created['id']}", json={"config": created["config"], "is_enabled": False}, headers=auth)
    assert updated.status_code == 200
    assert updated.json()["is_enabled"] is False
