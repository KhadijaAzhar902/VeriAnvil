"""Celery tasks for the dedicated `exec` queue. Only the exec worker (EXEC_WORKER=1) has Docker access."""
from __future__ import annotations

import logging
import os
import uuid

from app.core.config import get_settings
from app.execution import service
from app.worker import celery_app

log = logging.getLogger(__name__)
_runner = None
_governor = None


def get_runner():
    global _runner
    if _runner is None:
        from app.execution.sandbox import DockerSandboxRunner
        _runner = DockerSandboxRunner()
    return _runner


def get_governor():
    global _governor
    if _governor is None:
        from app.execution.governor import RedisGovernor
        _governor = RedisGovernor()
    return _governor


@celery_app.task(bind=True, name="evalforge.exec.job", max_retries=get_settings().exec_job_max_retries + 1, acks_late=True,
                 soft_time_limit=get_settings().exec_max_timeout_s + 90, time_limit=get_settings().exec_max_timeout_s + 120)
def run_job(self, job_id: str) -> str:
    jid = uuid.UUID(job_id)
    try:
        return service.execute_job(jid, get_runner(), get_governor(), self.request.retries)
    except service.Deferred:
        celery_app.send_task("evalforge.exec.job", args=[job_id], queue="exec", countdown=3)  # no capacity: re-enqueue, not a retry
        return "deferred"
    except service.TransientExecError as exc:
        if self.request.retries >= get_settings().exec_job_max_retries:
            service.fail_job_permanently(jid, f"gave up after {self.request.retries} retries: {exc}")
            return "failed"
        raise self.retry(exc=exc, countdown=min(2 ** self.request.retries * 2, 30))
    except Exception as exc:  # noqa: BLE001 - never leave a job running forever
        log.exception("exec job %s crashed", job_id)
        service.fail_job_permanently(jid, f"{type(exc).__name__}: {exc}")
        return "failed"


@celery_app.task(name="evalforge.exec.sweep")
def sweep() -> dict:
    """Janitor + redispatch of queued jobs whose message was lost. Safe to run repeatedly."""
    from app.core.db import SessionLocal
    from sqlalchemy import select
    from app.models import EvaluationRun
    removed = 0
    try:
        from app.execution.janitor import sweep_containers
        removed = sweep_containers(get_runner().client)
    except Exception:  # noqa: BLE001
        log.exception("janitor failed")
    n = 0
    with SessionLocal() as db:
        for rid in db.scalars(select(EvaluationRun.id).where(EvaluationRun.kind.in_(["oracle", "model_eval"]), EvaluationRun.status.in_(["queued", "running"]))):
            run = db.get(EvaluationRun, rid)
            for jid in service.requeue_run(db, run):
                celery_app.send_task("evalforge.exec.job", args=[str(jid)], queue="exec")
                n += 1
    return {"containers_removed": removed, "redispatched": n}


if os.environ.get("EXEC_WORKER") == "1":
    from celery.signals import worker_ready

    @worker_ready.connect
    def _on_ready(**_):
        sweep.delay()
