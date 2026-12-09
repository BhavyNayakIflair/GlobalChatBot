import json
import logging

from app.core import cache
from app.core.config import settings
from app.core.jobs import enqueue_job, process_job, register_handler
from app.core.observability import JsonLogFormatter, get_request_id, scrub_sentry_event
from app.models import Job


def test_request_id_header_and_json_logging_and_job_propagation(client, auth, chatbot, monkeypatch):
    res = client.get("/healthz", headers={"X-Request-ID": "req-trace-123"})
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}
    assert res.headers["x-request-id"] == "req-trace-123"

    # JsonLogFormatter scrubs PII and includes request_id
    monkeypatch.setattr(settings, "pii_redact_logs", True)
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="User email alice@example.com failed",
        args=(),
        exc_info=None,
    )
    record.request_id = "req-trace-123"
    parsed = json.loads(formatter.format(record))
    assert parsed["request_id"] == "req-trace-123"
    assert "alice@example.com" not in parsed["message"]

    # Propagate request_id through enqueue_job -> worker process_job
    observed_req_ids = []

    def trace_handler(_db, _job):
        observed_req_ids.append(get_request_id())
        return {"ok": True}

    register_handler("trace_job", trace_handler)
    from app.core.database import SessionLocal
    from app.core.observability import request_id_ctx

    tok = request_id_ctx.set("req-from-api-999")
    try:
        with SessionLocal() as db:
            job = enqueue_job(db, "trace_job", {"x": 1}, tenant_id=chatbot.get("tenant_id"), chatbot_id=chatbot["id"])
            job_id = job.id
    finally:
        request_id_ctx.reset(tok)

    assert process_job(job_id) is True
    assert observed_req_ids == ["req-from-api-999"]


def test_readyz_status_and_prometheus_metrics_endpoint(client, monkeypatch):
    from app import main as app_main

    # When Redis is configured and down, /readyz returns 503
    import redis

    def _broken_redis(*_args, **_kwargs):
        raise redis.ConnectionError("redis unreachable")

    monkeypatch.setattr(app_main, "_resolved_redis_url", lambda: "redis://localhost:6379/0")
    monkeypatch.setattr(redis.Redis, "from_url", staticmethod(_broken_redis))
    not_ready = client.get("/readyz")
    assert not_ready.status_code == 503
    assert "error:" in not_ready.json()["checks"]["redis"]

    # When Redis is disabled (or healthy), /readyz returns 200
    monkeypatch.setattr(app_main, "_resolved_redis_url", lambda: None)
    ready = client.get("/readyz")
    assert ready.status_code == 200
    assert ready.json()["checks"]["database"] == "ok"
    assert ready.json()["checks"]["redis"] == "disabled"

    st = client.get("/api/status")
    assert st.status_code == 200
    assert st.json()["status"] == "ok"

    # Metrics open when METRICS_TOKEN is empty
    m = client.get("/metrics")
    assert m.status_code == 200
    assert "gcb_http_requests_total" in m.text
    assert "gcb_job_queue_depth" in m.text

    # Metrics protected when METRICS_TOKEN is set
    monkeypatch.setattr(settings, "metrics_token", "prom-secret")
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer prom-secret"}).status_code == 200


def test_sentry_pii_scrubbing():
    event = {
        "request": {"headers": {"Authorization": "Bearer abc", "Cookie": "a=b", "User-Agent": "ua"}, "cookies": {"a": "b"}},
        "user": {"id": "u1", "email": "alice@example.com", "ip_address": "1.2.3.4"},
    }
    cleaned = scrub_sentry_event(event)
    assert cleaned["request"]["headers"]["Authorization"] == "[Filtered]"
    assert cleaned["request"]["headers"]["Cookie"] == "[Filtered]"
    assert "cookies" not in cleaned["request"]
    assert "email" not in cleaned["user"]
    assert "ip_address" not in cleaned["user"]


def test_hot_config_cache_invalidation_and_pagination(client, auth, chatbot, monkeypatch):
    store = {}

    class FakeRedis:
        def get(self, k):
            return store.get(k)

        def set(self, k, v, ex=None):
            store[k] = v

        def delete(self, k):
            store.pop(k, None)

    monkeypatch.setattr(cache, "get_redis", lambda: FakeRedis())
    key = chatbot["public_key"]

    cfg1 = client.get(f"/api/public/chatbots/{key}/config")
    assert cfg1.status_code == 200
    assert f"botcfg:{key}" in store

    # Updating chatbot invalidates cache
    client.patch(f"/api/chatbots/{chatbot['id']}", json={"name": "Updated Name"}, headers=auth)
    assert f"botcfg:{key}" not in store

    cfg2 = client.get(f"/api/public/chatbots/{key}/config")
    assert cfg2.json()["name"] == "Updated Name"

    # Pagination params accepted on list endpoints
    assert client.get("/api/chatbots", params={"limit": 1, "offset": 0}, headers=auth).status_code == 200
    assert client.get("/api/leads", params={"limit": 10, "offset": 0}, headers=auth).status_code == 200
