"""Dedicated periodic scheduler loop for delayed job sweeping, idle conversations, knowledge syncs, and GDPR retention."""

import logging
import signal
import time

from app.core.jobs import sweep_due_jobs
from app.core.observability import configure_logging, init_sentry
from app.worker import sweep_due_knowledge_syncs, sweep_idle_conversations, sweep_retention_purge

logger = logging.getLogger("scheduler")


def run_scheduler_loop(interval_seconds: int = 15) -> None:
    configure_logging()
    init_sentry()
    logger.info("Scheduler started (interval=%ds)", interval_seconds)
    running = True

    def stop_signal(_sig, _frame):
        nonlocal running
        logger.info("Scheduler shutting down...")
        running = False

    signal.signal(signal.SIGINT, stop_signal)
    signal.signal(signal.SIGTERM, stop_signal)

    while running:
        try:
            sweep_due_jobs(process_directly_if_no_redis=False)
            sweep_idle_conversations()
            sweep_due_knowledge_syncs()
            sweep_retention_purge()
        except Exception:
            logger.exception("Scheduler tick failed")
        for _ in range(interval_seconds):
            if not running:
                break
            time.sleep(1)


if __name__ == "__main__":
    run_scheduler_loop()
