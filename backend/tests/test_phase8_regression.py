"""Phase 8 regression, migration integrity, worker/job lifecycle, and delivery unit tests."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import sqlalchemy as sa
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from cryptography.fernet import Fernet

from app.core.config import settings
from app.core.crypto import ENC_PREFIX, decrypt_secret, encrypt_secret, rotate_secret
from app.core.database import SessionLocal
from app.core.jobs import compute_retry_delay, enqueue_job, process_job, sweep_due_jobs
from app.core.safe_http import UnsafeURLError
from app.integrations import encrypt_integration_config
from app.integrations.delivery import (
    DeliveryResult,
    _scrub_internal_ips,
    classify_http_exception,
    map_crm_payload,
    sign_webhook_body,
)
from app.models import Chatbot, Conversation, Integration, IntegrationCall
from app.models.job import Job
from app.worker import handle_crm_webhook, handle_email_notification, handle_reindex_embeddings, sweep_idle_conversations
from tests.conftest import register


def test_delivery_error_classification_and_ip_scrubbing():
    req = httpx.Request("POST", "https://hooks.example.com/hook")

    code, msg, sc = classify_http_exception(UnsafeURLError("Target resolves to private IP"), "https://hooks.example.com")
    assert code == "blocked_host" and msg.startswith("blocked:") and sc is None

    code, msg, sc = classify_http_exception(httpx.ReadTimeout("timed out", request=req), "https://hooks.example.com")
    assert code == "timeout" and "timeout" in msg and sc is None

    resp_404 = httpx.Response(404, request=httpx.Request("POST", "https://n8n.example.com/webhook/abc"))
    code, msg, sc = classify_http_exception(
        httpx.HTTPStatusError("404", request=resp_404.request, response=resp_404),
        "https://n8n.example.com/webhook/abc",
    )
    assert code == "http_404" and sc == 404 and "Production URL" in msg

    resp_401 = httpx.Response(401, request=req)
    code, msg, sc = classify_http_exception(httpx.HTTPStatusError("401", request=req, response=resp_401), "https://crm.example.com")
    assert code == "http_401" and sc == 401

    conn_refused = httpx.ConnectError("Connection refused to 10.0.0.5:5678", request=req)
    conn_refused.__cause__ = ConnectionRefusedError()
    code, msg, _ = classify_http_exception(conn_refused, "https://crm.example.com")
    assert code == "connection_refused"

    # Internal IPs not entered by tenant must be scrubbed
    scrubbed = _scrub_internal_ips("dial tcp 10.20.30.40:5432 -> 192.168.10.50:8000 failed", "http://192.168.10.50:8000/hook")
    assert "[internal-ip]" in scrubbed
    assert "10.20.30.40" not in scrubbed
    assert "192.168.10.50" in scrubbed


def test_crm_provider_mapping_variants_and_hmac():
    lead = {"name": "Grace Hopper", "email": "grace@example.com", "phone": "+15551234", "note": "Enterprise"}
    env = {"event": "lead.created", "lead": lead}

    hubspot, _ = map_crm_payload("HubSpot", env)
    assert hubspot["properties"]["firstname"] == "Grace"
    assert hubspot["properties"]["lastname"] == "Hopper"

    sf, _ = map_crm_payload("Salesforce", env)
    assert sf["FirstName"] == "Grace" and sf["LeadSource"] == "Global Chatbot"

    zoho, _ = map_crm_payload("Zoho CRM", env)
    assert zoho["data"][0]["Email"] == "grace@example.com"

    pipe, _ = map_crm_payload("Pipedrive", env)
    assert pipe["name"] == "Grace Hopper" and pipe["email"][0]["primary"] is True

    other, _ = map_crm_payload("Other", env)
    assert other == env

    sig = sign_webhook_body("my-secret", b'{"ok":true}')
    assert sig.startswith("sha256=") and len(sig) == 71


def test_crypto_key_rotation_and_prod_guard(monkeypatch):
    key_old = Fernet.generate_key().decode("ascii")
    key_new = Fernet.generate_key().decode("ascii")

    monkeypatch.setattr(settings, "integration_encryption_key", key_old)
    cipher_old = encrypt_secret("top-secret-token")
    assert cipher_old.startswith(ENC_PREFIX)

    # Rotate with new primary key first, old key second
    monkeypatch.setattr(settings, "integration_encryption_key", f"{key_new},{key_old}")
    assert decrypt_secret(cipher_old) == "top-secret-token"
    rotated = rotate_secret(cipher_old)
    assert rotated != cipher_old

    # Now drop old key; rotated token still decrypts cleanly
    monkeypatch.setattr(settings, "integration_encryption_key", key_new)
    assert decrypt_secret(rotated) == "top-secret-token"

    # Corrupt/wrong-key token raises ValueError
    with pytest.raises(ValueError, match="INTEGRATION_ENCRYPTION_KEY"):
        decrypt_secret(cipher_old)

    # Production requires explicit key
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "integration_encryption_key", "")
    with pytest.raises(RuntimeError, match="INTEGRATION_ENCRYPTION_KEY"):
        encrypt_secret("secret")


def test_jobs_api_retry_dead_letter_backoff_and_worker_health(client, monkeypatch):
    headers = register(client)
    bot = client.post("/api/chatbots", headers=headers, json={"name": "JobBot"}).json()
    bot_id = bot["id"]

    # Health check gracefully handles unavailable Redis in tests
    monkeypatch.setattr("app.core.jobs.get_redis", lambda: (_ for _ in ()).throw(ConnectionError("no redis")))
    health_res = client.get("/api/jobs/worker/health", headers=headers)
    assert health_res.status_code == 200
    assert health_res.json()["worker_alive"] is False

    # Verify exponential backoff grows with attempts within bounds
    d1 = compute_retry_delay(1)
    d2 = compute_retry_delay(2)
    assert 2.0 <= d1 <= 2.5 and 4.0 <= d2 <= 5.0 and d2 > d1

    # Enqueue job that will fail into failed -> dead_letter -> manual retry -> completed
    with SessionLocal() as db:
        tenant_id = db.get(Chatbot, bot_id).tenant_id
        job = enqueue_job(
            db,
            job_type="reindex_embeddings",
            payload={"chatbot_id": bot_id},
            tenant_id=tenant_id,
            chatbot_id=bot_id,
            max_retries=2,
            execute_inline=False,
        )
        job_id = job.id
        assert job.status == "queued"

    # Simulate handler raising on run -> failed with next_retry_at
    monkeypatch.setattr("app.worker.get_embedder", lambda: None)
    assert process_job(job_id) is False
    job_res = client.get(f"/api/jobs/{job_id}", headers=headers)
    assert job_res.status_code == 200
    assert job_res.json()["status"] == "failed"

    # Second failure -> dead_letter
    assert process_job(job_id) is False
    list_res = client.get(f"/api/chatbots/{bot_id}/jobs?status=dead_letter", headers=headers)
    assert list_res.status_code == 200
    assert any(j["id"] == job_id for j in list_res.json())

    # Retry via API resets status to queued
    retry_res = client.post(f"/api/jobs/{job_id}/retry", headers=headers)
    assert retry_res.status_code == 200
    assert retry_res.json()["status"] == "queued"
    assert retry_res.json()["retries"] == 0

    # Sweeper executes due job directly in fail-soft mode when process_directly_if_no_redis=True
    with SessionLocal() as db:
        j = db.get(Job, job_id)
        j.created_at = datetime.now(timezone.utc) - timedelta(seconds=30)
        db.commit()

    monkeypatch.setattr("app.worker.get_embedder", lambda: object())
    monkeypatch.setattr("app.worker.chunks_needing_embedding", lambda db, embedder, cid: [])
    moved = sweep_due_jobs(process_directly_if_no_redis=True)
    assert moved >= 1

    done_res = client.get(f"/api/jobs/{job_id}", headers=headers)
    assert done_res.json()["status"] == "completed"
    # Idempotency: re-running completed job is a no-op returning True
    assert process_job(job_id) is True


def test_worker_integration_handlers_and_idle_sweep(client, monkeypatch):
    headers = register(client, email="worker@example.com")
    bot = client.post("/api/chatbots", headers=headers, json={"name": "WorkerBot"}).json()
    bot_id = bot["id"]

    with SessionLocal() as db:
        tenant_id = db.get(Chatbot, bot_id).tenant_id
        crm_int = Integration(
            chatbot_id=bot_id,
            type="crm_webhook",
            config=encrypt_integration_config("crm_webhook", {"webhook_url": "https://crm.example.com/hook", "secret": "s3cr3t"}),
            is_enabled=True,
        )
        email_int = Integration(
            chatbot_id=bot_id,
            type="email",
            config=encrypt_integration_config("email", {"recipient": "sales@example.com"}),
            is_enabled=True,
        )
        db.add_all([crm_int, email_int])
        db.flush()
        call = IntegrationCall(
            chatbot_id=bot_id,
            integration_id=crm_int.id,
            integration_type="crm_webhook",
            api_name="lead.created",
            status="queued",
            request_meta={},
            response_meta={},
        )
        conv = Conversation(
            chatbot_id=bot_id,
            visitor_id="vis-idle",
            status="open",
            updated_at=datetime.now(timezone.utc) - timedelta(hours=24),
        )
        db.add_all([call, conv])
        db.commit()

        crm_job = Job(
            job_type="crm_webhook",
            payload={"integration_id": crm_int.id, "integration_call_id": call.id, "payload": {"event": "lead.created"}},
            tenant_id=tenant_id,
            chatbot_id=bot_id,
        )
        email_job = Job(
            job_type="email_notification",
            payload={"integration_id": email_int.id, "subject": "Hi", "body": "Body"},
            tenant_id=tenant_id,
            chatbot_id=bot_id,
        )
        db.add_all([crm_job, email_job])
        db.commit()

        monkeypatch.setattr(
            "app.worker.deliver_webhook",
            lambda cfg, payload: DeliveryResult(ok=True, status_code=200, latency_ms=14, response_preview="ok"),
        )
        res_crm = handle_crm_webhook(db, crm_job)
        assert res_crm["delivered"] is True and res_crm["latency_ms"] == 14
        db.refresh(call)
        assert call.status == "success" and call.status_code == 200

        monkeypatch.setattr(
            "app.worker.send_email_detailed",
            lambda cfg, subj, body: DeliveryResult(ok=False, error_code="smtp_error", error_message="auth failed", latency_ms=25),
        )
        with pytest.raises(RuntimeError, match="auth failed"):
            handle_email_notification(db, email_job)

    # Test idle conversation sweep emits conversation.ended once
    dispatched = []
    monkeypatch.setattr("app.worker.dispatch_webhook_event", lambda db, cb, ints, **kw: dispatched.append(kw["event"]) or [])
    ended_count = sweep_idle_conversations()
    assert ended_count == 1
    assert dispatched == ["conversation.ended"]
    # Second run does not double-emit
    assert sweep_idle_conversations() == 0


def test_scheduler_exits_cleanly_on_signal(monkeypatch):
    from app import scheduler

    calls = []
    monkeypatch.setattr(scheduler, "configure_logging", lambda: None)
    monkeypatch.setattr(scheduler, "init_sentry", lambda: None)
    monkeypatch.setattr(scheduler, "sweep_due_jobs", lambda **_kw: calls.append("jobs") or 0)
    monkeypatch.setattr(scheduler, "sweep_idle_conversations", lambda: calls.append("idle") or 0)
    monkeypatch.setattr(scheduler, "sweep_due_knowledge_syncs", lambda: calls.append("sync") or 0)

    def _stop_on_purge():
        calls.append("purge")
        import signal as _sig

        _sig.raise_signal(_sig.SIGTERM)

    monkeypatch.setattr(scheduler, "sweep_retention_purge", _stop_on_purge)
    scheduler.run_scheduler_loop(interval_seconds=1)
    assert calls == ["jobs", "idle", "sync", "purge"]


def test_alembic_linear_history_and_phase1_migration_roundtrip(tmp_path):
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    script = ScriptDirectory.from_config(cfg)

    # Single linear head, reversible down to base
    heads = script.get_heads()
    assert len(heads) == 1
    revisions = list(script.walk_revisions())
    assert len(revisions) >= 11

    # Directly test Phase 1 data-encryption migration upgrade + downgrade on SQLite
    import importlib.util

    mig_path = backend_dir / "migrations/versions/e2f7a8b9c0d1_phase1_integrations_encryption.py"
    spec = importlib.util.spec_from_file_location("mig_phase1", mig_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    db_url = f"sqlite:///{tmp_path / 'mig.db'}"
    mig_engine = sa.create_engine(db_url)
    with mig_engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE integrations (id VARCHAR(36) PRIMARY KEY, type VARCHAR(50), config JSON)"))
        conn.execute(
            sa.text(
                "CREATE TABLE integration_calls (id VARCHAR(36) PRIMARY KEY, conversation_id VARCHAR(36) NOT NULL, status VARCHAR(20))"
            )
        )
        conn.execute(sa.text("CREATE TABLE jobs (id VARCHAR(36) PRIMARY KEY, status VARCHAR(20))"))
        conn.execute(
            sa.text("INSERT INTO integrations (id, type, config) VALUES ('i1', 'crm_webhook', :cfg)"),
            {"cfg": '{"webhook_url":"https://hook.example.com","secret":"plain-secret"}'},
        )

        ctx = MigrationContext.configure(conn)
        with patch.object(mod, "op", Operations(ctx)):
            mod.upgrade()

        row = conn.execute(sa.text("SELECT config FROM integrations WHERE id='i1'")).scalar_one()
        assert ENC_PREFIX in row
        assert "plain-secret" not in row

        cols = {c["name"] for c in sa.inspect(conn).get_columns("integration_calls")}
        assert {"status_code", "latency_ms", "error_code"}.issubset(cols)
        assert "next_retry_at" in {c["name"] for c in sa.inspect(conn).get_columns("jobs")}

        with patch.object(mod, "op", Operations(ctx)):
            mod.downgrade()

        restored = conn.execute(sa.text("SELECT config FROM integrations WHERE id='i1'")).scalar_one()
        assert "plain-secret" in restored
        assert ENC_PREFIX not in restored
