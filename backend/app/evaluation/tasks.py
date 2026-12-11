"""Celery tasks on the `eval` queue. The eval worker calls model providers (network) but has NO Docker access: candidates are
executed by the exec worker through the Phase 3 sandbox."""
from __future__ import annotations

import logging
import os
import uuid

from app.core.config import get_settings
from app.evaluation import service
from app.worker import celery_app

log = logging.getLogger(__name__)
_limiter = None


def get_limiter():
    global _limiter
    if _limiter is None:
        from app.evaluation.limiter import RedisLimiter
        _limiter = RedisLimiter()
    return _limiter


@celery_app.task(bind=True, name="evalforge.eval.trial", max_retries=5, acks_late=True, soft_time_limit=600, time_limit=660)
def eval_trial(self, trial_id: str) -> str:
    tid = uuid.UUID(trial_id)
    try:
        return service.run_trial(tid, get_limiter())
    except service.Deferred:
        celery_app.send_task("evalforge.eval.trial", args=[trial_id], queue="eval", countdown=2)  # provider concurrency limit: re-enqueue, not a retry
        return "deferred"
    except Exception as exc:  # noqa: BLE001
        from sqlalchemy.exc import OperationalError, InterfaceError
        if isinstance(exc, (OperationalError, InterfaceError)) and self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=min(2 ** self.request.retries * 2, 30))
        log.exception("eval trial %s crashed", trial_id)
        service.fail_trial_permanently(tid, f"{type(exc).__name__}: {exc}")
        return "failed"


@celery_app.task(bind=True, name="evalforge.eval.judge", max_retries=3, acks_late=True, soft_time_limit=300, time_limit=360)
def eval_judge(self, trial_id: str) -> str:
    try:
        return service.run_judge(uuid.UUID(trial_id), get_limiter())
    except service.Deferred:
        celery_app.send_task("evalforge.eval.judge", args=[trial_id], queue="eval", countdown=2)
        return "deferred"
    except Exception:  # noqa: BLE001
        log.exception("judge %s crashed", trial_id)
        return "failed"


@celery_app.task(name="evalforge.eval.sweep")
def sweep() -> dict:
    """Redispatch trials whose message was lost (broker restart, worker crash). Safe to repeat: claims are atomic."""
    from sqlalchemy import select
    from app.core.db import SessionLocal
    from app.models import EvalTrial, EvaluationRun
    n = 0
    with SessionLocal() as db:
        for rid in db.scalars(select(EvaluationRun.id).where(EvaluationRun.kind == "model_eval", EvaluationRun.status.in_(["queued", "running"]))):
            for tid in service.pending_trial_ids(db, rid):
                celery_app.send_task("evalforge.eval.trial", args=[str(tid)], queue="eval")
                n += 1
            for t in db.scalars(select(EvalTrial.id).where(EvalTrial.run_id == rid, EvalTrial.judge.is_not(None))):
                tr = db.get(EvalTrial, t)
                if tr.judge.get("status") == "pending":
                    celery_app.send_task("evalforge.eval.judge", args=[str(t)], queue="eval")
    return {"redispatched": n}


if os.environ.get("EVAL_WORKER") == "1":
    from celery.signals import worker_ready

    @worker_ready.connect
    def _on_ready(**_):
        sweep.delay()
