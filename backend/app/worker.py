from celery import Celery

from app.core.config import get_settings

celery_app = Celery("evalforge", broker=get_settings().redis_url, backend=get_settings().redis_url, include=["app.qc.tasks", "app.execution.tasks", "app.evaluation.tasks"])
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    task_soft_time_limit=240,
    task_time_limit=300,
    result_expires=3600,
    task_routes={"evalforge.exec.*": {"queue": "exec"}, "evalforge.eval.*": {"queue": "eval"}},
    broker_transport_options={"visibility_timeout": 900},
)


@celery_app.task(name="evalforge.ping")
def ping() -> str:
    """Connectivity probe for the worker pipeline."""
    return "pong"
