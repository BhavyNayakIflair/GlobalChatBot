"""Background job tracking and management endpoints for the Admin UI."""

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app.api.deps import DB, CurrentUser, OwnedChatbot
from app.core.jobs import enqueue_job, get_worker_heartbeat, requeue_job
from app.models.job import Job
from app.schemas import JobOut, KnowledgeUrlCreate

router = APIRouter(tags=["jobs"])


@router.get("/jobs/worker/health")
def worker_health(user: CurrentUser):
    """Return Redis connectivity and background worker heartbeat status."""
    return get_worker_heartbeat()


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job_status(job_id: str, user: CurrentUser, db: DB):
    """Poll the status and progress (0-100%) of any background job owned by the user's tenant."""
    job = db.get(Job, job_id)
    if not job or (job.tenant_id and job.tenant_id != user.tenant_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return job


@router.post("/jobs/{job_id}/retry", response_model=JobOut)
def retry_job(job_id: str, user: CurrentUser, db: DB):
    """Manually re-queue a failed or dead-letter job."""
    job = db.get(Job, job_id)
    if not job or (job.tenant_id and job.tenant_id != user.tenant_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    if job.status not in ("failed", "dead_letter"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only failed or dead-letter jobs can be retried")
    return requeue_job(db, job)


@router.get("/chatbots/{chatbot_id}/jobs", response_model=list[JobOut])
def list_chatbot_jobs(
    chatbot: OwnedChatbot,
    db: DB,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(50, ge=1, le=100),
):
    """List recent background jobs for this chatbot, optionally filtered by status."""
    stmt = select(Job).where(Job.chatbot_id == chatbot.id)
    if status_filter:
        stmt = stmt.where(Job.status == status_filter)
    stmt = stmt.order_by(Job.created_at.desc()).limit(limit)
    return list(db.scalars(stmt).all())


@router.post("/chatbots/{chatbot_id}/jobs/crawl", response_model=JobOut, status_code=202)
def enqueue_url_crawl(body: KnowledgeUrlCreate, chatbot: OwnedChatbot, db: DB):
    """Enqueue an asynchronous URL crawl job with status and progress reporting."""
    job = enqueue_job(
        db,
        job_type="url_crawl",
        payload={"url": body.url, "title": body.title, "chatbot_id": chatbot.id},
        tenant_id=chatbot.tenant_id,
        chatbot_id=chatbot.id,
        max_retries=3,
    )
    return job


@router.post("/chatbots/{chatbot_id}/jobs/reindex", response_model=JobOut, status_code=202)
def enqueue_reindex(chatbot: OwnedChatbot, db: DB):
    """Enqueue an asynchronous embedding reindexing job."""
    job = enqueue_job(
        db,
        job_type="reindex_embeddings",
        payload={"chatbot_id": chatbot.id},
        tenant_id=chatbot.tenant_id,
        chatbot_id=chatbot.id,
        max_retries=3,
    )
    return job
