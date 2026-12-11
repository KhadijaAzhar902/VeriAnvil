import uuid

from app.core.config import get_settings
from app.qc.service import QCTransientError, execute_qc_run, mark_failed
from app.worker import celery_app

MAX_RETRIES = get_settings().qc_max_retries


@celery_app.task(bind=True, name="evalforge.qc.run", max_retries=MAX_RETRIES, acks_late=True)
def run_qc(self, run_id: str) -> str:
    """Idempotent: re-delivery of the same run is a no-op. Transient failures retry with exponential backoff (bounded)."""
    rid = uuid.UUID(run_id)
    try:
        return execute_qc_run(rid)
    except QCTransientError as exc:
        if self.request.retries >= self.max_retries:
            mark_failed(rid, f"gave up after {self.request.retries} retries: {exc}")
            return "failed"
        raise self.retry(exc=exc, countdown=min(2 ** self.request.retries * 2, 60))
