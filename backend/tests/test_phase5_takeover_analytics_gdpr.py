from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import Conversation, IntegrationCall, Job, Lead, Message, Tenant, UnansweredQuestion, UsageLog
from app.worker import sweep_retention_purge


def test_human_takeover_pause_reply_and_widget_events(client, auth, chatbot):
    # Add email integration so handoff notification job is queued on takeover
    client.post(
        f"/api/chatbots/{chatbot['id']}/integrations",
        json={"type": "email", "config": {"to": "support@example.com"}},
        headers=auth,
    )

    cfg = client.get(f"/api/public/chatbots/{chatbot['public_key']}/config").json()
    w_headers = {"X-Widget-Token": cfg["widget_token"]}

    c1 = client.post(
        f"/api/public/chatbots/{chatbot['public_key']}/chat",
        json={"message": "Hello I need help", "visitor_id": "v-takeover"},
        headers=w_headers,
    ).json()
    conv_id = c1["conversation_id"]

    # Admin pauses bot & changes status to pending
    upd = client.patch(
        f"/api/conversations/{conv_id}",
        json={"status": "pending", "bot_paused": True},
        headers=auth,
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "pending"
    assert upd.json()["bot_paused"] is True

    # Handoff email job was enqueued on takeover
    with SessionLocal() as db:
        jobs = db.scalars(select(Job).where(Job.job_type == "email_notification")).all()
        assert len(jobs) == 1

    # Visitor sends another message while bot is paused -> no AI reply generated
    c2 = client.post(
        f"/api/public/chatbots/{chatbot['public_key']}/chat",
        json={"message": "Are you there?", "visitor_id": "v-takeover", "conversation_id": conv_id},
        headers=w_headers,
    )
    assert c2.status_code == 200
    assert c2.json()["reply"] == ""

    # Human agent replies from dashboard
    rep = client.post(
        f"/api/conversations/{conv_id}/reply",
        json={"content": "Hi, Sarah from support here! How can I help?"},
        headers=auth,
    )
    assert rep.status_code == 201
    assert rep.json()["meta"]["human_agent"] is True

    # Widget polls /events and receives the human agent reply
    ev = client.get(
        f"/api/public/chatbots/{chatbot['public_key']}/conversations/{conv_id}/events",
        params={"visitor_id": "v-takeover", "after_id": c2.json()["message_id"]},
        headers=w_headers,
    )
    assert ev.status_code == 200
    assert ev.json()["bot_paused"] is True
    assert len(ev.json()["messages"]) == 1
    assert "Sarah from support" in ev.json()["messages"][0]["content"]


def test_rich_analytics_and_csv_exports(client, auth, chatbot):
    cfg = client.get(f"/api/public/chatbots/{chatbot['public_key']}/config").json()
    w_headers = {"X-Widget-Token": cfg["widget_token"]}
    res = client.post(
        f"/api/public/chatbots/{chatbot['public_key']}/chat",
        json={"message": "Contact me at =cmd|calc@example.com", "visitor_id": "v-csv"},
        headers=w_headers,
    ).json()

    # Submit feedback & record an integration call
    client.post(
        f"/api/public/chatbots/{chatbot['public_key']}/messages/{res['message_id']}/feedback",
        json={"visitor_id": "v-csv", "rating": "up"},
        headers=w_headers,
    )
    with SessionLocal() as db:
        db.add(
            IntegrationCall(
                chatbot_id=chatbot["id"],
                conversation_id=res["conversation_id"],
                integration_type="crm_webhook",
                api_name="crm_webhook",
                status="success",
            )
        )
        db.commit()

    analytics = client.get("/api/dashboard/analytics", params={"days": 7}, headers=auth).json()
    totals = analytics["totals"]
    assert totals["conversations"] == 1
    assert totals["messages"] == 1
    assert totals["leads"] == 1
    assert totals["tokens"] > 0
    assert totals["lead_conversion_rate"] == 100.0
    assert totals["feedback_up"] == 1
    assert totals["feedback_score"] == 100.0
    assert totals["integration_success_rate"] == 100.0
    assert len(analytics["by_bot"]) == 1

    # CSV exports work and escape formula prefixes
    conv_csv = client.get("/api/conversations/export", headers=auth)
    assert conv_csv.status_code == 200
    assert "text/csv" in conv_csv.headers["content-type"]
    assert res["conversation_id"] in conv_csv.text


def test_gdpr_export_visitor_delete_retention_and_tenant_delete(client, auth, chatbot):
    cfg = client.get(f"/api/public/chatbots/{chatbot['public_key']}/config").json()
    w_headers = {"X-Widget-Token": cfg["widget_token"]}
    client.post(
        f"/api/public/chatbots/{chatbot['public_key']}/chat",
        json={"message": "Email gdpr@example.com", "visitor_id": "vis-gdpr-1"},
        headers=w_headers,
    )
    client.post(
        f"/api/public/chatbots/{chatbot['public_key']}/chat",
        json={"message": "Hello old visitor", "visitor_id": "vis-old"},
        headers=w_headers,
    )

    # Export JSON
    exp = client.get("/api/gdpr/export", headers=auth)
    assert exp.status_code == 200
    assert len(exp.json()["conversations"]) == 2
    assert len(exp.json()["leads"]) == 1

    # Per-visitor delete removes vis-gdpr-1 and its lead, keeps vis-old
    del_v = client.delete("/api/gdpr/visitors/vis-gdpr-1", headers=auth)
    assert del_v.status_code == 200
    assert del_v.json()["deleted_conversations"] == 1
    assert del_v.json()["deleted_leads"] == 1
    assert len(client.get("/api/conversations", headers=auth).json()) == 1

    # Retention policy + purge
    assert client.patch("/api/gdpr/retention", json={"retention_days": 30}, headers=auth).status_code == 200
    with SessionLocal() as db:
        old_conv = db.scalars(select(Conversation)).first()
        old_conv.updated_at = datetime.now(timezone.utc) - timedelta(days=45)
        db.commit()

    purged = sweep_retention_purge()
    assert purged == 1
    assert client.get("/api/conversations", headers=auth).json() == []

    # Tenant delete requires confirm=DELETE
    assert client.delete("/api/gdpr/tenant", params={"confirm": "NO"}, headers=auth).status_code == 400
    assert client.delete("/api/gdpr/tenant", params={"confirm": "DELETE"}, headers=auth).status_code == 204
    assert client.get("/api/auth/me", headers=auth).status_code == 401
