import logging
import uuid

log = logging.getLogger(__name__)


def enqueue_qc(run_id: uuid.UUID) -> bool:
    """Publish the run to the broker. Returns False (run stays 'queued', re-dispatchable) if the broker is unreachable."""
    try:
        from app.worker import celery_app
        celery_app.send_task("evalforge.qc.run", args=[str(run_id)])
        return True
    except Exception:  # noqa: BLE001
        log.exception("could not enqueue QC run %s", run_id)
        return False
