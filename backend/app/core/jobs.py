"""Background job management and dispatching using Redis queue with database persistence.

Supports retries, dead-letter state, and progress tracking for:
- URL crawl / sitemap
- File ingestion & embedding
- CRM webhooks & email notifications
"""

import json
import logging
from datetime import datetime, timezone
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.redis_client import get_redis
from app.models.job import Job

logger = logging.getLogger(__name__)

JOB_QUEUE_KEY = "jobs:queue"
JOB_DEAD_LETTER_KEY = "jobs:dead_letter"

JobHandler = Callable[[Session, Job], dict[str, Any]]
_HANDLERS: dict[str, JobHandler] = {}


def register_handler(job_type: str, fn: JobHandler) -> None:
    """Register a handler function for a specific job_type."""
    _HANDLERS[job_type] = fn


def enqueue_job(
    db: Session,
    job_type: str,
    payload: dict[str, Any],
    tenant_id: str | None = None,
    chatbot_id: str | None = None,
    max_retries: int = 3,
    execute_inline: bool = False,
) -> Job:
    """Create a Job record in the database and push its ID to the Redis queue."""
    job = Job(
        tenant_id=tenant_id,
        chatbot_id=chatbot_id,
        job_type=job_type,
        status="queued",
        progress=0,
        payload=payload,
        result={},
        retries=0,
        max_retries=max_retries,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    if execute_inline:
        process_job(job.id)
        db.refresh(job)
        return job

    try:
        r = get_redis()
        r.rpush(JOB_QUEUE_KEY, job.id)
    except Exception as e:
        logger.warning("Could not push job %s to Redis (%s), will execute inline", job.id, e)
        process_job(job.id)
        db.refresh(job)

    return job


def update_job_progress(db: Session, job_id: str, progress: int, status: str = "running") -> None:
    """Helper for job handlers to report percentage progress (0-100)."""
    job = db.get(Job, job_id)
    if job:
        job.progress = max(0, min(100, progress))
        job.status = status
        db.commit()


def process_job(job_id: str) -> bool:
    """Fetch and execute a single job by its ID. Handles progress, retries, and dead-lettering."""
    if not _HANDLERS:
        try:
            import app.worker  # noqa: F401
        except Exception:
            pass

    with SessionLocal() as db:

        job = db.get(Job, job_id)
        if not job:
            logger.error("Job %s not found in database", job_id)
            return False

        handler = _HANDLERS.get(job.job_type)
        if not handler:
            job.status = "dead_letter"
            job.error_message = f"No handler registered for job_type: {job.job_type}"
            db.commit()
            return False

        job.status = "running"
        job.error_message = None
        db.commit()

        try:
            result = handler(db, job)
            job.status = "completed"
            job.progress = 100
            job.result = result or {}
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
            logger.info("Job %s (%s) completed successfully", job.id, job.job_type)
            return True
        except Exception as exc:
            job.retries += 1
            job.error_message = str(exc)
            logger.exception("Error executing job %s (attempt %d/%d)", job.id, job.retries, job.max_retries)

            if job.retries >= job.max_retries:
                job.status = "dead_letter"
                db.commit()
                try:
                    r = get_redis()
                    r.rpush(JOB_DEAD_LETTER_KEY, job.id)
                except Exception:
                    pass
            else:
                job.status = "failed"
                db.commit()
                try:
                    r = get_redis()
                    r.rpush(JOB_QUEUE_KEY, job.id)
                except Exception:
                    pass
            return False


def process_next_queued_job(timeout: int = 1) -> bool:
    """Pop one job ID from Redis and process it. Useful for test suites and worker loops."""
    try:
        r = get_redis()
        # brpop returns (key, value) or None on timeout
        item = r.brpop(JOB_QUEUE_KEY, timeout=timeout)
        if item:
            _, job_id = item
            return process_job(job_id)
    except Exception as e:
        logger.debug("process_next_queued_job Redis error: %s", e)
    return False
