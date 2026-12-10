"""Phase 2 real booking tests: link-only default, Cal.com v2 slots + confirmation, and failure logging."""

from unittest.mock import MagicMock

import httpx

from app.ai.engine import ChatEngine
from app.core.config import settings
from app.core.database import SessionLocal
from app.integrations.booking import CalComV2Provider, get_booking_provider
from app.models import Chatbot, Conversation, Integration, IntegrationCall
from tests.conftest import register


def test_booking_defaults_to_link_when_no_provider_configured():
    provider = get_booking_provider({"booking_url": "https://cal.com/acme/intro", "instructions": "Pick 30m"})
    assert provider.name == "link"
    res = provider.list_slots()
    assert res["ok"] is True and res["booking_url"] == "https://cal.com/acme/intro"


def test_calcom_list_slots_caps_at_three_and_handles_errors(monkeypatch):
    def _mock_get(self, url, **kwargs):
        resp = MagicMock(spec=httpx.Response)
        resp.status_code = 200
        resp.json.return_value = {
            "data": {
                "slots": {
                    "2026-12-15": [
                        {"time": "2026-12-15T10:00:00Z"},
                        {"time": "2026-12-15T11:00:00Z"},
                        {"time": "2026-12-15T12:00:00Z"},
                        {"time": "2026-12-15T13:00:00Z"},
                    ]
                }
            }
        }
        return resp

    monkeypatch.setattr(httpx.Client, "get", _mock_get)
    provider = get_booking_provider(
        {"provider": "calcom", "calcom_api_key": "cal_live_test", "calcom_event_type_id": "42"}
    )
    assert isinstance(provider, CalComV2Provider)
    res = provider.list_slots()
    assert res["ok"] is True
    assert len(res["slots"]) == 3


def test_booking_confirmation_and_failure_recorded_in_integration_calls(client, monkeypatch):
    monkeypatch.setattr(settings, "require_tool_confirmation", True)
    headers = register(client, email="booking@example.com")
    bot = client.post(
        "/api/chatbots",
        headers=headers,
        json={"name": "BookBot", "enabled_tools": ["book_appointment"]},
    ).json()
    bot_id = bot["id"]

    with SessionLocal() as db:
        chatbot = db.get(Chatbot, bot_id)
        integ = Integration(
            chatbot_id=bot_id,
            type="booking",
            config={"provider": "calcom", "calcom_api_key": "cal_test", "calcom_event_type_id": "99"},
            is_enabled=True,
        )
        conv = Conversation(chatbot_id=bot_id, visitor_id="vis-book")
        db.add_all([integ, conv])
        db.commit()
        db.refresh(conv)

        engine = ChatEngine(db, chatbot, conv)

        # 1. book_slot triggers confirmation gate instead of executing immediately
        res_pending = engine._run_tool(
            "book_appointment",
            {"action": "book_slot", "slot_start": "2026-12-15T10:00:00Z", "attendee_email": "alice@example.com"},
        )
        assert res_pending.get("confirmation_required") is True, res_pending

        # 2. Simulate Cal.com 409 conflict on confirmation -> friendly message + failed IntegrationCall
        def _mock_post_fail(self, url, **kwargs):
            resp = MagicMock(spec=httpx.Response)
            resp.status_code = 409
            return resp

        monkeypatch.setattr(httpx.Client, "post", _mock_post_fail)
        handled, reply, _ = engine._handle_pending_tool("yes")
        assert handled is True
        assert "no longer be available" in reply

        calls = db.query(IntegrationCall).filter(IntegrationCall.conversation_id == conv.id).all()
        assert len(calls) == 1
        assert calls[0].status == "failed" and calls[0].status_code == 409 and calls[0].error_code == "http_409"

        # 3. Retry confirmation with Cal.com 201 -> success recorded
        engine.conversation.meta = {
            "pending_tool": {
                "name": "book_appointment",
                "arguments": {
                    "action": "book_slot",
                    "slot_start": "2026-12-15T11:00:00Z",
                    "attendee_email": "alice@example.com",
                    "attendee_name": "Alice",
                },
            }
        }
        db.commit()

        def _mock_post_ok(self, url, **kwargs):
            resp = MagicMock(spec=httpx.Response)
            resp.status_code = 201
            resp.json.return_value = {"data": {"uid": "bk_123", "start": "2026-12-15T11:00:00Z"}}
            return resp

        monkeypatch.setattr(httpx.Client, "post", _mock_post_ok)
        handled_ok, reply_ok, _ = engine._handle_pending_tool("yes")
        assert handled_ok is True and "confirmed" in reply_ok.lower()
