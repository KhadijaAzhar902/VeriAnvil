import uuid

import redis
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.models import Benchmark, EvaluationRun, ExecutionResult, Finding, Task
from app.schemas import (
    BenchmarkCreate, BenchmarkOut, CountItem, FindingOut, Overview, RunCreate, RunOut, TaskOut,
)

health = APIRouter(prefix="/health", tags=["health"])
api = APIRouter(prefix="/api/v1")


@health.get("/live")
def live():
    return {"status": "ok"}


@health.get("/ready")
def ready(db: Session = Depends(get_db)):
    checks: dict[str, str] = {}
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["database"] = f"error: {type(exc).__name__}"
    try:
        r = redis.Redis.from_url(get_settings().redis_url, socket_connect_timeout=1, socket_timeout=1)
        r.ping()
        checks["redis"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["redis"] = f"error: {type(exc).__name__}"
    ok = all(v == "ok" for v in checks.values())
    body = {"status": "ok" if ok else "degraded", "checks": checks, "version": get_settings().app_version}
    if not ok:
        raise HTTPException(status_code=503, detail=body)
    return body


def _benchmark_out(db: Session, b: Benchmark) -> BenchmarkOut:
    out = BenchmarkOut.model_validate(b)
    out.task_count = db.scalar(select(func.count()).select_from(Task).where(Task.benchmark_id == b.id)) or 0
    out.run_count = db.scalar(select(func.count()).select_from(EvaluationRun).where(EvaluationRun.benchmark_id == b.id)) or 0
    return out


@api.get("/benchmarks", response_model=list[BenchmarkOut])
def list_benchmarks(db: Session = Depends(get_db), limit: int = Query(100, le=500), offset: int = 0):
    rows = db.scalars(select(Benchmark).order_by(Benchmark.created_at.desc()).limit(limit).offset(offset)).all()
    return [_benchmark_out(db, b) for b in rows]


@api.post("/benchmarks", response_model=BenchmarkOut, status_code=201)
def create_benchmark(body: BenchmarkCreate, db: Session = Depends(get_db)):
    slugs = [t.slug for t in body.tasks]
    if len(slugs) != len(set(slugs)):
        raise HTTPException(422, "duplicate task slugs")
    b = Benchmark(**body.model_dump(exclude={"tasks"}))
    b.tasks = [Task(**t.model_dump()) for t in body.tasks]
    db.add(b)
    db.commit()
    return _benchmark_out(db, b)


@api.get("/benchmarks/{benchmark_id}", response_model=BenchmarkOut)
def get_benchmark(benchmark_id: uuid.UUID, db: Session = Depends(get_db)):
    b = db.get(Benchmark, benchmark_id)
    if not b:
        raise HTTPException(404, "benchmark not found")
    return _benchmark_out(db, b)


@api.get("/benchmarks/{benchmark_id}/tasks", response_model=list[TaskOut])
def list_tasks(benchmark_id: uuid.UUID, db: Session = Depends(get_db)):
    if not db.get(Benchmark, benchmark_id):
        raise HTTPException(404, "benchmark not found")
    return db.scalars(select(Task).where(Task.benchmark_id == benchmark_id).order_by(Task.slug)).all()


@api.get("/runs", response_model=list[RunOut])
def list_runs(db: Session = Depends(get_db), limit: int = Query(50, le=500)):
    return db.scalars(select(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(limit)).all()


@api.post("/runs", response_model=RunOut, status_code=201)
def create_run(body: RunCreate, db: Session = Depends(get_db)):
    """Queues a run record. Phase 1 has no executor: the run stays `queued`."""
    if not db.get(Benchmark, body.benchmark_id):
        raise HTTPException(404, "benchmark not found")
    run = EvaluationRun(benchmark_id=body.benchmark_id, kind=body.kind.value,
                        model_provider=body.model_provider, model_name=body.model_name)
    db.add(run)
    db.commit()
    return run


@api.get("/findings", response_model=list[FindingOut])
def list_findings(db: Session = Depends(get_db), severity: str | None = None, limit: int = Query(100, le=500)):
    q = select(Finding).order_by(Finding.created_at.desc()).limit(limit)
    if severity:
        q = q.where(Finding.severity == severity)
    return db.scalars(q).all()


def _counts(db: Session, col) -> list[CountItem]:
    return [CountItem(key=str(k), count=c) for k, c in db.execute(select(col, func.count()).group_by(col)).all()]


@api.get("/stats/overview", response_model=Overview)
def overview(db: Session = Depends(get_db)):
    def n(model):
        return db.scalar(select(func.count()).select_from(model)) or 0

    recent = db.scalars(select(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(8)).all()
    return Overview(
        benchmarks=n(Benchmark), tasks=n(Task), runs=n(EvaluationRun), findings=n(Finding),
        execution_results=n(ExecutionResult),
        runs_by_status=_counts(db, EvaluationRun.status),
        findings_by_severity=_counts(db, Finding.severity),
        findings_by_category=_counts(db, Finding.category),
        recent_runs=recent,
    )
