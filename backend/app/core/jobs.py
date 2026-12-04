"""Background job management and dispatching using Redis queue with database persistence.

Supports exponential backoff with jitter, dead-letter state, worker heartbeats,
idempotent execution, and fail-soft DB sweeping when Redis is unavailable.
"""

import json
import logging
import os
import random
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import redis
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.observability import JOB_EXECUTIONS, JOB_QUEUE_DEPTH, get_request_id, request_id_ctx
from app.core.redis_client import get_redis
from app.models.job import Job

logger = logging.getLogger(__name__)

JOB_QUEUE_KEY = "jobs:queue"
JOB_DELAYED_KEY = "jobs:delayed"
JOB_DEAD_LETTER_KEY = "jobs:dead_letter"
WORKER_HEARTBEAT_KEY = "jobs:worker:heartbeat"

JobHandler = Callable[[Session, Job], dict[str, Any]]
_HANDLERS: dict[str, JobHandler] = {}


def register_handler(job_type: str, fn: JobHandler) -> None:
    """Register a handler function for a specific job_type."""
    _HANDLERS[job_type] = fn


def compute_retry_delay(retries: int, *, base: float = 2.0, cap: float = 300.0) -> float:
    """Return exponential backoff delay in seconds with jitter."""
    exp = min(cap, base * (2 ** max(0, retries - 1)))
    return exp + random.uniform(0.0, min(2.0, exp * 0.25))


def enqueue_job(
    db: Session,
    job_type: str,
    payload: dict[str, Any],
    tenant_id: str | None = None,
    chatbot_id: str | None = None,
    max_retries: int = 3,
    execute_inline: bool = False,
) -> Job:
    """Create a Job record in the database and push its ID to Redis (fail-soft if Redis is down)."""
    enriched_payload = dict(payload or {})
    req_id = get_request_id()
    if req_id and "_request_id" not in enriched_payload:
        enriched_payload["_request_id"] = req_id

    job = Job(
        tenant_id=tenant_id,
        chatbot_id=chatbot_id,
        job_type=job_type,
        status="queued",
        progress=0,
        payload=enriched_payload,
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
    except Exception as exc:
        # Fail soft: keep job as 'queued' in DB for the periodic sweeper; never block chat requests.
        logger.warning("Redis unavailable; job %s (%s) left queued in DB (%s)", job.id, job_type, type(exc).__name__)

    return job


def requeue_job(db: Session, job: Job) -> Job:
    """Reset a failed or dead-letter job back to queued and push to Redis if available."""
    job.status = "queued"
    job.retries = 0
    job.progress = 0
    job.error_message = None
    job.next_retry_at = None
    job.completed_at = None
    db.commit()
    db.refresh(job)
    try:
        get_redis().rpush(JOB_QUEUE_KEY, job.id)
    except Exception as exc:
        logger.warning("Redis unavailable while requeuing job %s (%s)", job.id, type(exc).__name__)
    return job


def update_job_progress(db: Session, job_id: str, progress: int, status: str = "running") -> None:
    """Helper for job handlers to report percentage progress (0-100)."""
    job = db.get(Job, job_id)
    if job:
        job.progress = max(0, min(100, progress))
        job.status = status
        db.commit()


def process_job(job_id: str) -> bool:
    """Fetch and execute a single job by its ID. Handles progress, exponential backoff, and dead-lettering."""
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

        # Idempotency guard: already completed jobs are skipped safely.
        if job.status == "completed":
            logger.info("Job %s (%s) already completed; skipping duplicate execution", job.id, job.job_type)
            return True

        handler = _HANDLERS.get(job.job_type)
        if not handler:
            job.status = "dead_letter"
            job.error_message = f"No handler registered for job_type: {job.job_type}"
            db.commit()
            return False

        req_id = (job.payload or {}).get("_request_id") or f"job-{job.id[:12]}"
        req_token = request_id_ctx.set(str(req_id))

        job.status = "running"
        job.error_message = None
        db.commit()

        try:
            result = handler(db, job)
            job.status = "completed"
            job.progress = 100
            job.result = result or {}
            job.next_retry_at = None
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
            JOB_EXECUTIONS.labels(job_type=job.job_type, status="completed").inc()
            logger.info("Job %s (%s) completed successfully", job.id, job.job_type)
            return True
        except Exception as exc:
            job.retries += 1
            job.error_message = str(exc)
            logger.exception("Error executing job %s (attempt %d/%d)", job.id, job.retries, job.max_retries)

            if job.retries >= job.max_retries:
                job.status = "dead_letter"
                job.next_retry_at = None
                db.commit()
                JOB_EXECUTIONS.labels(job_type=job.job_type, status="dead_letter").inc()
                try:
                    get_redis().rpush(JOB_DEAD_LETTER_KEY, job.id)
                except Exception:
                    pass
            else:
                delay = compute_retry_delay(job.retries)
                next_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
                job.status = "failed"
                job.next_retry_at = next_at
                db.commit()
                JOB_EXECUTIONS.labels(job_type=job.job_type, status="failed").inc()
                try:
                    get_redis().zadd(JOB_DELAYED_KEY, {job.id: next_at.timestamp()})
                except Exception:
                    pass
            return False
        finally:
            request_id_ctx.reset(req_token)


def sweep_due_jobs(*, process_directly_if_no_redis: bool = False, limit: int = 50) -> int:
    """Move delayed Redis jobs whose backoff elapsed to the active queue, and sweep DB pending/retryable jobs."""
    now = datetime.now(timezone.utc)
    now_ts = now.timestamp()
    moved = 0

    redis_ok = False
    try:
        r = get_redis()
        due_ids = r.zrangebyscore(JOB_DELAYED_KEY, "-inf", now_ts, start=0, num=limit)
        if due_ids:
            pipe = r.pipeline()
            for jid in due_ids:
                pipe.zrem(JOB_DELAYED_KEY, jid)
                pipe.rpush(JOB_QUEUE_KEY, jid)
            pipe.execute()
            moved += len(due_ids)
        redis_ok = True
    except Exception:
        redis_ok = False

    with SessionLocal() as db:
        stale_cutoff = now - timedelta(seconds=10)
        stmt = (
            select(Job)
            .where(
                or_(
                    (Job.status == "failed") & (Job.next_retry_at.is_(None) | (Job.next_retry_at <= now)),
                    (Job.status == "queued") & (Job.created_at <= stale_cutoff),
                )
            )
            .order_by(Job.created_at.asc())
            .limit(limit)
        )
        due_jobs = list(db.scalars(stmt).all())
        for job in due_jobs:
            if redis_ok:
                try:
                    get_redis().rpush(JOB_QUEUE_KEY, job.id)
                    moved += 1
                except Exception:
                    break
            elif process_directly_if_no_redis:
                process_job(job.id)
                moved += 1
    return moved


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


def record_worker_heartbeat() -> bool:
    """Publish a short-lived worker liveness key in Redis."""
    try:
        payload = json.dumps({"timestamp": datetime.now(timezone.utc).isoformat(), "pid": os.getpid()})
        get_redis().set(WORKER_HEARTBEAT_KEY, payload, ex=30)
        return True
    except redis.RedisError:
        return False


def clear_worker_heartbeat() -> None:
    try:
        get_redis().delete(WORKER_HEARTBEAT_KEY)
    except Exception:
        pass


def get_worker_heartbeat() -> dict[str, Any]:
    """Read worker liveness state from Redis."""
    try:
        r = get_redis()
        r.ping()
        raw = r.get(WORKER_HEARTBEAT_KEY)
        if not raw:
            return {"redis_available": True, "worker_alive": False, "last_seen": None}
        data = json.loads(raw)
        return {
            "redis_available": True,
            "worker_alive": True,
            "last_seen": data.get("timestamp"),
            "pid": data.get("pid"),
        }
    except Exception:
        return {"redis_available": False, "worker_alive": False, "last_seen": None}


def refresh_queue_depth_metric(db: Session) -> int:
    """Update Prometheus gcb_job_queue_depth gauge from Redis/DB."""
    from sqlalchemy import func

    depth = 0
    try:
        depth = int(get_redis().llen(JOB_QUEUE_KEY))
    except Exception:
        depth = int(db.scalar(select(func.count(Job.id)).where(Job.status == "queued")) or 0)
    JOB_QUEUE_DEPTH.set(depth)
    return depth
