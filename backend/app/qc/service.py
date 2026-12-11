"""QC run lifecycle: create (idempotent), claim, execute, persist, fail. Used by the API and the Celery task."""
from __future__ import annotations

import json
import logging
import uuid
from datetime import timedelta
from typing import Callable

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError, InterfaceError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.ingest.package import PackageView
from app.ingest.service import storage_path
from app.models import Benchmark, BenchmarkVersion, EvaluationRun, Finding, RunKind, RunStatus, Task, utcnow
from app.qc import verdict as verdict_mod
from app.qc.engine import QCContext, REGISTRY, run_rules, ruleset_version
from app.qc.report import count_findings
from app.qc.rules.coverage import coverage_summary

log = logging.getLogger(__name__)


class QCTransientError(Exception):
    """Infrastructure hiccup (DB/storage); the Celery task retries with backoff."""


def create_qc_run(db: Session, version: BenchmarkVersion) -> tuple[EvaluationRun, bool]:
    """Idempotent: one queued/running/completed QC run per (version, ruleset). Returns (run, created)."""
    rv = ruleset_version()
    q = select(EvaluationRun).where(
        EvaluationRun.version_id == version.id, EvaluationRun.kind == RunKind.qc.value,
        EvaluationRun.ruleset_version == rv, EvaluationRun.status.in_(["queued", "running", "completed"]))
    if (existing := db.scalar(q)):
        return existing, False
    run = EvaluationRun(benchmark_id=version.benchmark_id, version_id=version.id, kind=RunKind.qc.value,
                        status=RunStatus.queued.value, ruleset_version=rv, progress_total=len(REGISTRY) or 0)
    db.add(run)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return db.scalar(q), False  # lost a race with an identical request
    return run, True


def requeue(db: Session, run: EvaluationRun) -> EvaluationRun:
    """Failed -> queued (same row, attempts preserved). Queued runs are returned as-is for re-dispatch."""
    if run.status == RunStatus.queued.value:
        return run
    if run.status != RunStatus.failed.value:
        raise ValueError(f"cannot requeue a run in state '{run.status}'")
    run.status, run.error, run.finished_at, run.progress_done = RunStatus.queued.value, None, None, 0
    run.ruleset_version = ruleset_version()
    db.commit()
    return run


def _claim(db: Session, run_id: uuid.UUID) -> bool:
    """Atomically move queued -> running (or take over a stale running run after a worker crash)."""
    now = utcnow()
    stale = now - timedelta(seconds=get_settings().qc_stale_run_seconds)
    res = db.execute(update(EvaluationRun).where(
        EvaluationRun.id == run_id,
        or_(EvaluationRun.status == RunStatus.queued.value,
            and_(EvaluationRun.status == RunStatus.running.value, EvaluationRun.started_at < stale)),
    ).values(status=RunStatus.running.value, started_at=now, finished_at=None, error=None, progress_done=0,
             attempts=EvaluationRun.attempts + 1))
    db.commit()
    return res.rowcount == 1


def mark_failed(run_id: uuid.UUID, error: str, session_factory: Callable[[], Session] = None) -> None:
    with (session_factory or SessionLocal)() as db:
        db.execute(update(EvaluationRun).where(EvaluationRun.id == run_id, EvaluationRun.status != RunStatus.completed.value)
                   .values(status=RunStatus.failed.value, error=error[:2000], finished_at=utcnow()))
        db.commit()


def execute_qc_run(run_id: uuid.UUID, session_factory: Callable[[], Session] | None = None) -> str:
    """Returns 'completed' | 'skipped' | 'failed'. Raises QCTransientError for retryable infrastructure errors."""
    factory = session_factory or SessionLocal
    with factory() as db:
        try:
            if not _claim(db, run_id):
                return "skipped"  # already running / completed / failed: idempotent no-op
        except (OperationalError, InterfaceError) as exc:
            raise QCTransientError(str(exc)) from exc
        try:
            return _execute_claimed(db, run_id)
        except (OperationalError, InterfaceError, DBAPIError) as exc:
            db.rollback()
            _release(db, run_id)
            raise QCTransientError(f"{type(exc).__name__}: {exc}") from exc
        except OSError as exc:
            db.rollback()
            if isinstance(exc, FileNotFoundError):
                _fail(db, run_id, f"package archive missing from storage: {exc}")
                return "failed"
            _release(db, run_id)
            raise QCTransientError(f"storage error: {exc}") from exc
        except Exception as exc:  # noqa: BLE001 - permanent failure: recorded, never silently dropped
            db.rollback()
            log.exception("QC run %s failed", run_id)
            _fail(db, run_id, f"{type(exc).__name__}: {exc}")
            return "failed"


def _release(db: Session, run_id: uuid.UUID) -> None:
    try:
        db.execute(update(EvaluationRun).where(EvaluationRun.id == run_id, EvaluationRun.status == "running").values(status="queued"))
        db.commit()
    except Exception:  # noqa: BLE001 - stale-run takeover covers a dead DB
        db.rollback()


def _fail(db: Session, run_id: uuid.UUID, msg: str) -> None:
    db.execute(update(EvaluationRun).where(EvaluationRun.id == run_id).values(
        status=RunStatus.failed.value, error=msg[:2000], finished_at=utcnow()))
    db.commit()


def _execute_claimed(db: Session, run_id: uuid.UUID) -> str:
    run = db.get(EvaluationRun, run_id)
    version = db.get(BenchmarkVersion, run.version_id) if run.version_id else None
    if version is None:
        raise ValueError("QC run has no benchmark version (legacy Phase 1 run)")
    path = storage_path(version.sha256)
    if not path.exists():
        raise FileNotFoundError(str(path))

    last = [0]

    def progress(done: int, total: int) -> None:
        if done - last[0] >= 5 or done == total:  # batched to keep DB chatter low
            last[0] = done
            db.execute(update(EvaluationRun).where(EvaluationRun.id == run_id).values(progress_done=done, progress_total=total))
            db.commit()

    with PackageView(path) as pkg:
        raw = json.loads(pkg.read("manifest.json") or b"null")
        ctx = QCContext(pkg, raw)
        drafts, rule_errors = run_rules(ctx, progress)
        coverage = coverage_summary(ctx)
        tasks_total = len(ctx.tasks)
        tasks_analyzed = len(ctx.valid_tasks)

    slug_to_task = {t.slug: t.id for t in db.scalars(select(Task).where(Task.version_id == version.id))}
    db.execute(delete(Finding).where(Finding.run_id == run_id))  # idempotent re-execution
    dicts = []
    for d in drafts:
        db.add(Finding(
            run_id=run_id, task_id=slug_to_task.get(d.task), task_slug=d.task, rule_id=d.rule_id, category=d.category,
            severity=d.severity, confidence=d.confidence, title=d.title, message=d.message, file_path=d.file,
            evidence=d.evidence, remediation=d.remediation, fingerprint=d.fingerprint))
        dicts.append({"rule_id": d.rule_id, "severity": d.severity, "confidence": d.confidence, "category": d.category})
    verdict = verdict_mod.decide(dicts, rule_errors)

    run.summary = {
        "verdict": verdict, "counts": count_findings(dicts), "rules_executed": len(REGISTRY), "rule_errors": rule_errors,
        "coverage": coverage, "tasks_total": tasks_total, "tasks_analyzed": tasks_analyzed,
    }
    run.verdict, run.status, run.finished_at = verdict["value"], RunStatus.completed.value, utcnow()
    run.progress_done = run.progress_total = len(REGISTRY)
    version.verdict = verdict["value"]
    bm = db.get(Benchmark, version.benchmark_id)
    latest = db.scalar(select(BenchmarkVersion).where(BenchmarkVersion.benchmark_id == bm.id).order_by(BenchmarkVersion.created_at.desc()).limit(1))
    if latest and latest.id == version.id:
        bm.verdict = verdict["value"]
    db.commit()
    return "completed"
