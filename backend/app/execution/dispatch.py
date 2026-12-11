import logging
import uuid

log = logging.getLogger(__name__)


def enqueue_jobs(job_ids: list[uuid.UUID]) -> int:
    """Publish one message per job to the exec queue. Returns how many were published; unsent jobs stay 'queued' (sweep redispatches)."""
    sent = 0
    try:
        from app.worker import celery_app
        for j in job_ids:
            celery_app.send_task("evalforge.exec.job", args=[str(j)], queue="exec")
            sent += 1
    except Exception:  # noqa: BLE001
        log.exception("could not enqueue exec jobs")
    return sent
