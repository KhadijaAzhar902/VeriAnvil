"""Execution API. State-changing endpoints require the operator bearer token; reads are open like the rest of the API."""
from __future__ import annotations

import hmac
import json
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.execution import dispatch as exec_dispatch, service, trust, workspace
from app.execution.governor import limits
from app.models import Benchmark, BenchmarkVersion, EvaluationRun, ExecutionResult, Finding, RunKind
from app.qc.engine import ruleset_version
from app.schemas import FindingOut, RunOut

router = APIRouter(prefix="/api/v1/execution", tags=["execution"])
REPORT_SCHEMA = "evalforge.execution-report/1"


def require_operator(authorization: str | None = Header(default=None)) -> None:
    token = get_settings().operator_token
    if not token:
        raise HTTPException(503, detail={"code": "EXECUTION_DISABLED", "message": "Execution control is disabled: OPERATOR_TOKEN is not configured."})
    supplied = authorization[7:] if authorization and authorization.lower().startswith("bearer ") else ""
    if not hmac.compare_digest(supplied.encode(), token.encode()):
        raise HTTPException(401, detail={"code": "UNAUTHORIZED", "message": "Valid operator token required."}, headers={"WWW-Authenticate": "Bearer"})


def _enqueue(job_ids: list[uuid.UUID]) -> int:  # module-level so tests can monkeypatch
    return exec_dispatch.enqueue_jobs(job_ids)


class ExecRunCreate(BaseModel):
    version_id: uuid.UUID
    repeats: int | None = Field(default=None, ge=1, le=50)


class JobOut(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    task_slug: str
    phase: str
    control_id: str
    repeat_index: int
    status: str
    outcome: str | None
    attempts: int
    exit_code: int | None
    duration_ms: int | None
    peak_memory_mb: float | None
    oom_killed: bool
    timed_out: bool
    started_at: Any
    finished_at: Any
    created_at: Any
    result_digest: str | None
    summary: dict
    error: str | None
    worker: str | None
    image: str | None


class JobDetail(JobOut):
    tests: list
    stdout_tail: str
    stderr_tail: str
    sandbox: dict
    container_id: str | None
    image_id: str | None


def _job(j: ExecutionResult, detail: bool = False):
    d = {k: getattr(j, k) for k in JobOut.model_fields if k != "id"} | {"id": j.id}
    d["peak_memory_mb"] = j.peak_memory_mb
    if detail:
        d |= {k: getattr(j, k) for k in ("tests", "stdout_tail", "stderr_tail", "sandbox", "container_id", "image_id")}
        return JobDetail(**d)
    return JobOut(**d)


def _run_out(db: Session, r: EvaluationRun) -> dict:
    from app.api.routes import _run_out as base
    out = base(db, r).model_dump(mode="json")
    out["config"] = {"repeats": r.config.get("repeats"), "runtime_image": r.config.get("runtime_image"),
                     "tasks": {k: {"controls": [c["id"] for c in p["controls"]], "problems": p["problems"], "limits": {x: p[x] for x in ("timeout_s", "memory_mb", "cpus")}}
                               for k, p in r.config.get("plans", {}).items()}}
    ver = db.get(BenchmarkVersion, r.version_id) if r.version_id else None
    out["version_sha256"] = ver.sha256 if ver else None
    out["static_verdict"] = ver.verdict if ver else None
    return out


def _get_run(db: Session, run_id: uuid.UUID) -> EvaluationRun:
    r = db.get(EvaluationRun, run_id)
    if not r or r.kind != RunKind.oracle.value:
        raise HTTPException(404, "execution run not found")
    return r


@router.get("/status")
def status(db: Session = Depends(get_db)):
    s = get_settings()
    usage = None
    try:
        from app.execution.governor import RedisGovernor
        usage = RedisGovernor().usage()
    except Exception:  # noqa: BLE001
        pass
    workers: list[str] = []
    try:
        from app.worker import celery_app
        workers = sorted((celery_app.control.inspect(timeout=0.8).ping() or {}).keys())
    except Exception:  # noqa: BLE001
        pass
    return {"enabled": s.exec_enabled, "control_configured": bool(s.operator_token), "runtime_image": s.exec_runtime_image,
            "capacity": limits(), "in_use": usage, "workers": workers, "trusted_packages": len(trust.trusted_hashes()),
            "untrusted_execution": "disabled",
            "limits": {"default_timeout_s": s.exec_default_timeout_s, "max_timeout_s": s.exec_max_timeout_s, "max_memory_mb": s.exec_max_memory_mb,
                       "max_cpus": s.exec_max_cpus, "pids": s.exec_pids_limit, "disk_mb": s.exec_disk_mb, "default_repeats": s.exec_default_repeats,
                       "max_repeats": s.exec_max_repeats}}


@router.post("/runs", response_model=None, status_code=202, dependencies=[Depends(require_operator)])
def create_run(body: ExecRunCreate, db: Session = Depends(get_db)):
    version = db.get(BenchmarkVersion, body.version_id)
    if not version:
        raise HTTPException(404, "version not found")
    try:
        run, created = service.create_runtime_run(db, version, body.repeats)
    except service.ExecutionBlocked as e:
        raise HTTPException(403, detail={"code": "EXECUTION_NOT_PERMITTED", "message": str(e)})
    except workspace.IntegrityError as e:
        raise HTTPException(409, detail={"code": "INTEGRITY", "message": str(e)})
    enq = _enqueue(service.job_ids(db, run.id)) if created else 0
    return {**_run_out(db, run), "created": created, "enqueued": enq}


@router.get("/runs", response_model=None)
def list_runs(db: Session = Depends(get_db), version_id: uuid.UUID | None = None, limit: int = Query(50, le=200)):
    q = select(EvaluationRun).where(EvaluationRun.kind == RunKind.oracle.value)
    if version_id:
        q = q.where(EvaluationRun.version_id == version_id)
    return [_run_out(db, r) for r in db.scalars(q.order_by(EvaluationRun.created_at.desc()).limit(limit))]


@router.get("/runs/{run_id}", response_model=None)
def get_run(run_id: uuid.UUID, db: Session = Depends(get_db)):
    return _run_out(db, _get_run(db, run_id))


@router.get("/runs/{run_id}/jobs", response_model=list[JobOut])
def run_jobs(run_id: uuid.UUID, db: Session = Depends(get_db)):
    _get_run(db, run_id)
    return [_job(j) for j in db.scalars(select(ExecutionResult).where(ExecutionResult.run_id == run_id)
                                       .order_by(ExecutionResult.task_slug, ExecutionResult.control_id, ExecutionResult.repeat_index))]


@router.get("/runs/{run_id}/findings", response_model=list[FindingOut])
def run_findings(run_id: uuid.UUID, db: Session = Depends(get_db)):
    _get_run(db, run_id)
    return list(db.scalars(select(Finding).where(Finding.run_id == run_id).order_by(Finding.task_slug, Finding.rule_id)))


@router.get("/jobs/{job_id}", response_model=JobDetail)
def get_job(job_id: uuid.UUID, db: Session = Depends(get_db)):
    j = db.get(ExecutionResult, job_id)
    if not j:
        raise HTTPException(404, "job not found")
    return _job(j, True)


@router.post("/runs/{run_id}/requeue", response_model=None, dependencies=[Depends(require_operator)])
def requeue(run_id: uuid.UUID, db: Session = Depends(get_db)):
    r = _get_run(db, run_id)
    try:
        ids = service.requeue_run(db, r)
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"requeued": len(ids), "enqueued": _enqueue(ids)}


@router.post("/runs/{run_id}/cancel", response_model=None, dependencies=[Depends(require_operator)])
def cancel(run_id: uuid.UUID, db: Session = Depends(get_db)):
    r = _get_run(db, run_id)
    try:
        service.cancel_run(db, r)
    except ValueError as e:
        raise HTTPException(409, str(e))
    return _run_out(db, r)


@router.get("/runs/{run_id}/report")
def report(run_id: uuid.UUID, download: bool = False, db: Session = Depends(get_db)):
    r = _get_run(db, run_id)
    jobs = list(db.scalars(select(ExecutionResult).where(ExecutionResult.run_id == run_id)
                           .order_by(ExecutionResult.task_slug, ExecutionResult.control_id, ExecutionResult.repeat_index)))
    findings = list(db.scalars(select(Finding).where(Finding.run_id == run_id).order_by(Finding.task_slug, Finding.rule_id)))
    ver = db.get(BenchmarkVersion, r.version_id)
    bm = db.get(Benchmark, r.benchmark_id)
    static = db.scalar(select(EvaluationRun).where(EvaluationRun.version_id == r.version_id, EvaluationRun.kind == "qc", EvaluationRun.status == "completed")
                       .order_by(EvaluationRun.created_at.desc()).limit(1))
    doc = {
        "schema": REPORT_SCHEMA, "generated_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "benchmark": {"id": str(bm.id), "name": bm.name, "version": ver.version, "sha256": ver.sha256},
        "static_qc": {"verdict": ver.verdict, "run_id": str(static.id) if static else None, "ruleset_version": static.ruleset_version if static else None},
        "runtime": {"run_id": str(r.id), "status": r.status, "verdict": r.verdict, "summary": r.summary, "config": r.config, "started_at": r.started_at, "finished_at": r.finished_at},
        "findings": [{"rule_id": f.rule_id, "task": f.task_slug, "severity": f.severity, "title": f.title, "message": f.message, "evidence": f.evidence} for f in findings],
        "jobs": [json.loads(_job(j, True).model_dump_json()) for j in jobs],
        "caveats": ["Runtime PASS means the reference solution is consistent with its tests and known-incorrect controls are rejected; it does not prove complete correctness.",
                    "Docker isolation is not a sufficient boundary for hostile code; only allow-listed original fixtures are executed."],
    }
    body = json.dumps(doc, indent=2, default=str)
    headers = {"Content-Disposition": f'attachment; filename="execution-report-{str(run_id)[:8]}.json"'} if download else {}
    return Response(body, media_type="application/json", headers=headers)
