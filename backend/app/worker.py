from celery import Celery

from app.core.config import get_settings

celery_app = Celery("evalforge", broker=get_settings().redis_url, backend=get_settings().redis_url)


@celery_app.task(name="evalforge.ping")
def ping() -> str:
    """Connectivity probe for the worker pipeline. Real run tasks arrive in Phase 2+."""
    return "pong"
