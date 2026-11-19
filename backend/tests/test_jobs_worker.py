import app.worker  # noqa: F401 - register worker job handlers
from app.core.database import SessionLocal
from app.core.jobs import enqueue_job, process_job, register_handler
from app.models.job import Job
from app.models.knowledge import KnowledgeDocument



def test_enqueue_and_get_job(client, auth, chatbot):
    res = client.post(
        f"/api/chatbots/{chatbot['id']}/jobs/crawl",
        json={"url": "https://example.com/docs", "title": "Example Docs"},
        headers=auth,
    )
    assert res.status_code == 202
    job_data = res.json()
    assert job_data["status"] == "queued"
    assert job_data["job_type"] == "url_crawl"
    assert job_data["progress"] == 0

    # Poll status via API
    status_res = client.get(f"/api/jobs/{job_data['id']}", headers=auth)
    assert status_res.status_code == 200
    assert status_res.json()["id"] == job_data["id"]

    # List jobs for chatbot
    list_res = client.get(f"/api/chatbots/{chatbot['id']}/jobs", headers=auth)
    assert list_res.status_code == 200
    assert any(j["id"] == job_data["id"] for j in list_res.json())


def test_worker_processes_file_ingestion(client, auth, chatbot):
    with SessionLocal() as db:
        job = enqueue_job(
            db,
            job_type="file_ingestion",
            payload={
                "chatbot_id": chatbot["id"],
                "title": "Return Policy",
                "content": "Customers can return items within 30 days of purchase for a full refund.",
                "source_type": "text",
            },
            tenant_id=chatbot.get("tenant_id"),
            chatbot_id=chatbot["id"],
        )
        job_id = job.id

    # Process job with the worker
    success = process_job(job_id)
    assert success is True

    with SessionLocal() as db:
        updated_job = db.get(Job, job_id)
        assert updated_job.status == "completed"
        assert updated_job.progress == 100
        assert updated_job.completed_at is not None
        assert "document_id" in updated_job.result

        # Verify document was created
        doc = db.get(KnowledgeDocument, updated_job.result["document_id"])
        assert doc is not None
        assert doc.title == "Return Policy"
        assert len(doc.chunks) > 0


def test_worker_retries_and_dead_letter(client, auth, chatbot):
    # Register a failing job type
    call_count = 0

    def failing_handler(db, job):
        nonlocal call_count
        call_count += 1
        raise RuntimeError("External service connection timeout")

    register_handler("always_fail", failing_handler)

    with SessionLocal() as db:
        job = enqueue_job(
            db,
            job_type="always_fail",
            payload={"test": "data"},
            tenant_id=chatbot.get("tenant_id"),
            chatbot_id=chatbot["id"],
            max_retries=2,
        )
        job_id = job.id

    # First attempt: should fail, retries becomes 1
    assert process_job(job_id) is False
    with SessionLocal() as db:
        j1 = db.get(Job, job_id)
        assert j1.status == "failed"
        assert j1.retries == 1

    # Second attempt: exceeds max_retries (2), should move to dead_letter
    assert process_job(job_id) is False
    with SessionLocal() as db:
        j2 = db.get(Job, job_id)
        assert j2.status == "dead_letter"
        assert j2.retries == 2
        assert "External service connection timeout" in j2.error_message


def test_lead_notification_enqueues_background_jobs(client, auth, chatbot):
    # Add CRM webhook integration
    client.post(
        f"/api/chatbots/{chatbot['id']}/integrations",
        json={"type": "crm_webhook", "config": {"url": "https://crm.example.com/webhook"}},
        headers=auth,
    )

    # Trigger lead capture
    config = client.get(f"/api/public/chatbots/{chatbot['public_key']}/config")
    assert config.status_code == 200
    res = client.post(
        f"/api/public/chatbots/{chatbot['public_key']}/chat",
        json={
            "message": "My name is Alice and my email is alice@example.com, please contact me",
            "visitor_id": "vis-alice",
        },
        headers={"X-Widget-Token": config.json()["widget_token"]},
    )
    assert res.status_code == 200

    # Verify a job was enqueued for the crm_webhook
    with SessionLocal() as db:
        from sqlalchemy import select
        jobs = db.scalars(
            select(Job).where(Job.chatbot_id == chatbot["id"], Job.job_type == "crm_webhook")
        ).all()
        assert len(jobs) >= 1
        assert jobs[0].payload["payload"]["lead"]["email"] == "alice@example.com"


def test_crm_webhook_sends_shared_secret_header(monkeypatch):
    from app.integrations import crm

    requests = []
    monkeypatch.setattr(
        crm,
        "safe_request",
        lambda method, url, **kwargs: requests.append((method, url, kwargs)),
    )
    payload = {"event": "lead.created", "lead": {"email": "alice@example.com"}}

    assert crm.push_lead(
        {"url": "https://hooks.example/lead", "secret": "shared-secret"},
        payload,
    )
    assert requests == [
        (
            "POST",
            "https://hooks.example/lead",
            {
                "json": payload,
                "headers": {"X-Webhook-Secret": "shared-secret"},
                "timeout": 10,
            },
        )
    ]
