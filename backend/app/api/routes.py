import json
import uuid
from datetime import datetime, timezone

import redis
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from sqlalchemy import case, func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.ingest import service as ingest
from app.ingest.archive import ArchiveRejected
from app.ingest.manifest import manifest_json_schema
from app.models import (
    SEVERITY_ORDER, Benchmark, BenchmarkVersion, EvaluationRun, ExecutionResult, Finding, RunKind, Task,
)
from app.execution import trust
from app.execution.rules import RUNTIME_RULES
from app.qc import dispatch, service as qc
from app.qc.engine import REGISTRY, ruleset_version
from app.qc.report import build_report
from app.qc.verdict import POLICY_VERSION
from app.schemas import (
    BenchmarkCreate, BenchmarkDetail, BenchmarkOut, CountItem, FindingOut, FindingPage, Overview, RunCreate,
    RunOut, TaskOut, UploadResult, VersionOut,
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


# ---- serializers -----------------------------------------------------------------------------------------------
def _version_out(db: Session, v: BenchmarkVersion) -> VersionOut:
    out = VersionOut.model_validate(v)
    last = db.scalar(select(EvaluationRun).where(EvaluationRun.version_id == v.id, EvaluationRun.kind == "qc")
                     .order_by(EvaluationRun.created_at.desc()).limit(1))
    if last:
        out.latest_run_id, out.latest_run_status = last.id, last.status
    rt = db.scalar(select(EvaluationRun).where(EvaluationRun.version_id == v.id, EvaluationRun.kind == "oracle")
                   .order_by(EvaluationRun.created_at.desc()).limit(1))
    if rt:
        out.latest_runtime_run_id, out.latest_runtime_run_status = rt.id, rt.status
    why = trust.block_reason(v.sha256)
    out.executable, out.execution_block_reason = why is None, why
    return out


def _benchmark_out(db: Session, b: Benchmark, detail: bool = False):
    cls = BenchmarkDetail if detail else BenchmarkOut
    out = cls.model_validate(b, from_attributes=True) if not detail else BenchmarkDetail(
        **BenchmarkOut.model_validate(b).model_dump(), versions=[])
    latest = db.scalar(select(BenchmarkVersion).where(BenchmarkVersion.benchmark_id == b.id)
                       .order_by(BenchmarkVersion.created_at.desc()).limit(1))
    # task_count reflects the latest version (legacy JSON-created benchmarks have no versions)
    out.task_count = latest.task_count if latest else (
        db.scalar(select(func.count()).select_from(Task).where(Task.benchmark_id == b.id)) or 0)
    out.run_count = db.scalar(select(func.count()).select_from(EvaluationRun).where(EvaluationRun.benchmark_id == b.id)) or 0
    out.version_count = db.scalar(select(func.count()).select_from(BenchmarkVersion).where(BenchmarkVersion.benchmark_id == b.id)) or 0
    if detail:
        vs = db.scalars(select(BenchmarkVersion).where(BenchmarkVersion.benchmark_id == b.id).order_by(BenchmarkVersion.created_at.desc())).all()
        out.versions = [_version_out(db, v) for v in vs]
    return out


def _run_out(db: Session, r: EvaluationRun) -> RunOut:
    out = RunOut.model_validate(r)
    b = db.get(Benchmark, r.benchmark_id)
    out.benchmark_name = b.name if b else None
    if r.version_id and (v := db.get(BenchmarkVersion, r.version_id)):
        out.version_label = v.version
    return out


def _dispatch(run: EvaluationRun) -> bool:
    return dispatch.enqueue_qc(run.id)


# ---- schema / rule catalogue -----------------------------------------------------------------------------------
@api.get("/schema/manifest", tags=["reference"])
def manifest_schema():
    return manifest_json_schema()


@api.get("/rules", tags=["reference"])
def rules():
    ruleset_version()
    return {"ruleset_version": ruleset_version(), "verdict_policy": POLICY_VERSION,
            "rules": [r.meta() for r in sorted(REGISTRY.values(), key=lambda r: r.id)],
            "runtime_rules": [{"id": r.id, "title": r.title, "severity": r.severity, "category": r.category, "description": r.description,
                               "remediation": r.remediation} for r in sorted(RUNTIME_RULES.values(), key=lambda r: r.id)]}


# ---- ingestion -------------------------------------------------------------------------------------------------
@api.post("/packages", response_model=UploadResult, status_code=201, tags=["ingestion"])
def upload_package(file: UploadFile = File(...), auto_qc: bool = Query(True), db: Session = Depends(get_db)):
    s = get_settings()
    try:
        tmp, sha, size = ingest.save_upload(file.file, s)
    except ingest.UploadTooLarge:
        raise HTTPException(413, detail={"code": "ARC_TOO_LARGE", "violations": [
            {"code": "ARC_TOO_LARGE", "message": f"upload exceeds {s.max_upload_bytes} bytes", "path": None}]})
    try:
        res = ingest.ingest_package(db, tmp, sha, size, file.filename or "", s)
    except ArchiveRejected as exc:
        tmp.unlink(missing_ok=True)
        raise HTTPException(422, detail={"code": "PACKAGE_REJECTED", "violations": [v.as_dict() for v in exc.violations]})
    except ingest.VersionConflict as exc:
        tmp.unlink(missing_ok=True)
        raise HTTPException(409, detail={"code": "VERSION_CONFLICT", "violations": [
            {"code": "VERSION_CONFLICT", "message": str(exc), "path": None}]})
    run, enqueued = None, False
    if auto_qc:
        run, created = qc.create_qc_run(db, res.version)
        if run.status == "queued":
            enqueued = _dispatch(run)
    return UploadResult(benchmark=_benchmark_out(db, res.benchmark), version=_version_out(db, res.version),
                        run=_run_out(db, run) if run else None, deduplicated=res.deduplicated, enqueued=enqueued)


# ---- benchmarks ------------------------------------------------------------------------------------------------
@api.get("/benchmarks", response_model=list[BenchmarkOut], tags=["benchmarks"])
def list_benchmarks(db: Session = Depends(get_db), limit: int = Query(100, le=500), offset: int = 0):
    rows = db.scalars(select(Benchmark).order_by(Benchmark.created_at.desc()).limit(limit).offset(offset)).all()
    return [_benchmark_out(db, b) for b in rows]


@api.post("/benchmarks", response_model=BenchmarkOut, status_code=201, tags=["benchmarks"])
def create_benchmark(body: BenchmarkCreate, db: Session = Depends(get_db)):
    slugs = [t.slug for t in body.tasks]
    if len(slugs) != len(set(slugs)):
        raise HTTPException(422, "duplicate task slugs")
    b = Benchmark(**body.model_dump(exclude={"tasks"}))
    b.tasks = [Task(**t.model_dump()) for t in body.tasks]
    db.add(b)
    db.commit()
    return _benchmark_out(db, b)


@api.get("/benchmarks/{benchmark_id}", response_model=BenchmarkDetail, tags=["benchmarks"])
def get_benchmark(benchmark_id: uuid.UUID, db: Session = Depends(get_db)):
    b = db.get(Benchmark, benchmark_id)
    if not b:
        raise HTTPException(404, "benchmark not found")
    return _benchmark_out(db, b, detail=True)


@api.get("/benchmarks/{benchmark_id}/tasks", response_model=list[TaskOut], tags=["benchmarks"])
def list_tasks(benchmark_id: uuid.UUID, version_id: uuid.UUID | None = None, db: Session = Depends(get_db)):
    if not db.get(Benchmark, benchmark_id):
        raise HTTPException(404, "benchmark not found")
    q = select(Task).where(Task.benchmark_id == benchmark_id)
    if version_id:
        q = q.where(Task.version_id == version_id)
    return db.scalars(q.order_by(Task.slug)).all()


@api.get("/versions/{version_id}", response_model=VersionOut, tags=["benchmarks"])
def get_version(version_id: uuid.UUID, db: Session = Depends(get_db)):
    v = db.get(BenchmarkVersion, version_id)
    if not v:
        raise HTTPException(404, "version not found")
    return _version_out(db, v)


# ---- runs ------------------------------------------------------------------------------------------------------
@api.get("/runs", response_model=list[RunOut], tags=["runs"])
def list_runs(db: Session = Depends(get_db), limit: int = Query(50, le=500), version_id: uuid.UUID | None = None,
              benchmark_id: uuid.UUID | None = None):
    q = select(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(limit)
    if version_id:
        q = q.where(EvaluationRun.version_id == version_id)
    if benchmark_id:
        q = q.where(EvaluationRun.benchmark_id == benchmark_id)
    return [_run_out(db, r) for r in db.scalars(q).all()]


@api.post("/runs", response_model=RunOut, status_code=201, tags=["runs"])
def create_run(body: RunCreate, db: Session = Depends(get_db)):
    """Idempotent for QC: returns the existing queued/running/completed run for the same version and ruleset."""
    if body.kind != RunKind.qc:
        raise HTTPException(422, f"run kind '{body.kind.value}' is not available until a later phase")
    version = db.get(BenchmarkVersion, body.version_id) if body.version_id else None
    if body.version_id and not version:
        raise HTTPException(404, "version not found")
    if not version and body.benchmark_id:
        if not db.get(Benchmark, body.benchmark_id):
            raise HTTPException(404, "benchmark not found")
        version = db.scalar(select(BenchmarkVersion).where(BenchmarkVersion.benchmark_id == body.benchmark_id)
                            .order_by(BenchmarkVersion.created_at.desc()).limit(1))
        if not version:
            raise HTTPException(422, "benchmark has no uploaded package version to run QC on")
    if not version:
        raise HTTPException(422, "version_id (or benchmark_id) is required")
    run, created = qc.create_qc_run(db, version)
    if created:
        _dispatch(run)
    return _run_out(db, run)


@api.get("/runs/{run_id}", response_model=RunOut, tags=["runs"])
def get_run(run_id: uuid.UUID, db: Session = Depends(get_db)):
    r = db.get(EvaluationRun, run_id)
    if not r:
        raise HTTPException(404, "run not found")
    return _run_out(db, r)


@api.post("/runs/{run_id}/requeue", response_model=RunOut, tags=["runs"])
def requeue_run(run_id: uuid.UUID, db: Session = Depends(get_db)):
    r = db.get(EvaluationRun, run_id)
    if not r:
        raise HTTPException(404, "run not found")
    try:
        r = qc.requeue(db, r)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    except Exception:  # noqa: BLE001 - unique index: another active run exists for this version
        db.rollback()
        raise HTTPException(409, "another active QC run already exists for this version")
    _dispatch(r)
    return _run_out(db, r)


@api.get("/runs/{run_id}/findings", response_model=FindingPage, tags=["runs"])
def run_findings(run_id: uuid.UUID, db: Session = Depends(get_db), severity: list[str] = Query(default=[]),
                 category: list[str] = Query(default=[]), confidence: str | None = None, rule_id: str | None = None,
                 task: str | None = None, q: str | None = None, limit: int = Query(200, le=1000), offset: int = 0):
    if not db.get(EvaluationRun, run_id):
        raise HTTPException(404, "run not found")
    sev_rank = case(*[(Finding.severity == k, v) for k, v in SEVERITY_ORDER.items()], else_=-1)
    cond = [Finding.run_id == run_id]
    if severity:
        cond.append(Finding.severity.in_(severity))
    if category:
        cond.append(Finding.category.in_(category))
    if confidence:
        cond.append(Finding.confidence == confidence)
    if rule_id:
        cond.append(Finding.rule_id == rule_id)
    if task:
        cond.append(Finding.task_slug == task)
    if q:
        like = f"%{q.lower()}%"
        cond.append(func.lower(Finding.message).like(like) | func.lower(Finding.rule_id).like(like) | func.lower(func.coalesce(Finding.file_path, "")).like(like))
    total = db.scalar(select(func.count()).select_from(Finding).where(*cond)) or 0
    rows = db.scalars(select(Finding).where(*cond).order_by(sev_rank.desc(), Finding.rule_id, Finding.task_slug, Finding.file_path)
                      .limit(limit).offset(offset)).all()
    return FindingPage(total=total, items=[FindingOut.model_validate(f) for f in rows])


@api.get("/runs/{run_id}/report", tags=["runs"])
def run_report(run_id: uuid.UUID, download: bool = False, db: Session = Depends(get_db)):
    r = db.get(EvaluationRun, run_id)
    if not r:
        raise HTTPException(404, "run not found")
    if r.status != "completed":
        raise HTTPException(409, f"run is '{r.status}'; a report exists only for completed runs")
    sev_rank = case(*[(Finding.severity == k, v) for k, v in SEVERITY_ORDER.items()], else_=-1)
    fs = db.scalars(select(Finding).where(Finding.run_id == run_id).order_by(sev_rank.desc(), Finding.rule_id, Finding.task_slug, Finding.file_path)).all()
    # generated_at is the run completion time so the report is reproducible for a given run
    rep = build_report(r, fs, (r.finished_at or datetime.now(timezone.utc)).isoformat())
    headers = {}
    if download:
        name = f"evalforge-qc-{(r.benchmark.slug or 'benchmark')}-{r.version.version if r.version else 'na'}-{str(r.id)[:8]}.json"
        headers["Content-Disposition"] = f'attachment; filename="{name}"'
    return Response(json.dumps(rep, indent=2, sort_keys=False), media_type="application/json", headers=headers)


# ---- findings (global) & stats ---------------------------------------------------------------------------------
@api.get("/findings", response_model=list[FindingOut], tags=["findings"])
def list_findings(db: Session = Depends(get_db), severity: str | None = None, limit: int = Query(100, le=500)):
    q = select(Finding).order_by(Finding.created_at.desc()).limit(limit)
    if severity:
        q = q.where(Finding.severity == severity)
    return db.scalars(q).all()


def _counts(db: Session, col, *where) -> list[CountItem]:
    q = select(col, func.count()).group_by(col).order_by(func.count().desc())
    for w in where:
        q = q.where(w)
    return [CountItem(key=str(k), count=c) for k, c in db.execute(q).all() if k is not None]


@api.get("/stats/overview", response_model=Overview, tags=["stats"])
def overview(db: Session = Depends(get_db)):
    def n(model):
        return db.scalar(select(func.count()).select_from(model)) or 0

    recent = db.scalars(select(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(8)).all()
    return Overview(
        benchmarks=n(Benchmark), versions=n(BenchmarkVersion), tasks=n(Task), runs=n(EvaluationRun), findings=n(Finding),
        execution_results=n(ExecutionResult),
        runs_by_status=_counts(db, EvaluationRun.status),
        findings_by_severity=_counts(db, Finding.severity),
        findings_by_category=_counts(db, Finding.category),
        findings_by_confidence=_counts(db, Finding.confidence),
        verdicts=_counts(db, BenchmarkVersion.verdict),
        top_rules=_counts(db, Finding.rule_id)[:8],
        recent_runs=[_run_out(db, r) for r in recent],
        runtime_verdicts=_counts(db, BenchmarkVersion.runtime_verdict),
        job_outcomes=_counts(db, ExecutionResult.outcome),
    )
