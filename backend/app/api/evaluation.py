"""Evaluation API. State-changing endpoints need the operator token. Every payload is passed through credential redaction."""
from __future__ import annotations

import difflib
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.execution import require_operator
from app.core.config import get_settings
from app.core.db import get_db
from app.evaluation import prompts, service
from app.execution import service as exec_service, workspace
from app.llm import registry
from app.llm.redact import redact_obj
from app.models import Benchmark, BenchmarkVersion, EvalConfig, EvalTrial, EvaluationRun, PromptTemplate, RunKind

router = APIRouter(prefix="/api/v1/evaluations", tags=["evaluation"])
REPORT_SCHEMA = "evalforge.evaluation-report/1"


def _enqueue(ids: list[uuid.UUID]) -> int:  # module-level so tests can monkeypatch
    try:
        from app.worker import celery_app
        for i in ids:
            celery_app.send_task("evalforge.eval.trial", args=[str(i)], queue="eval")
        return len(ids)
    except Exception:  # noqa: BLE001
        return 0


class RunCreate(BaseModel):
    version_id: uuid.UUID
    config_id: uuid.UUID | None = None
    config: dict | None = None
    approve_billable: bool = False


class ConfigCreate(BaseModel):
    name: str
    config: dict


class PromptCreate(BaseModel):
    name: str
    response_format: str
    system: str
    template: str
    description: str = ""


def _get_run(db: Session, run_id: uuid.UUID) -> EvaluationRun:
    r = db.get(EvaluationRun, run_id)
    if not r or r.kind != RunKind.model_eval.value:
        raise HTTPException(404, "evaluation run not found")
    return r


def _run_out(db: Session, r: EvaluationRun) -> dict:
    from app.api.routes import _run_out as base
    out = base(db, r).model_dump(mode="json")
    cfg = r.config or {}
    counts = dict(db.execute(select(EvalTrial.status, func.count()).where(EvalTrial.run_id == r.id).group_by(EvalTrial.status)).all())
    out["config"] = redact_obj({"eval": cfg.get("eval"), "prompt": {k: cfg.get("prompt", {}).get(k) for k in ("name", "version", "hash", "format")},
                                "skipped_tasks": cfg.get("skipped_tasks"), "config_ref": cfg.get("config_ref"), "approved_billable": cfg.get("approved_billable")})
    out["contains_mock_results"] = bool(cfg.get("contains_mock"))
    out["trial_counts"] = counts
    out["summary"] = {k: v for k, v in (r.summary or {}).items() if k != "aggregate"}
    return out


def _trial_light(t: EvalTrial) -> dict:
    return redact_obj({"id": str(t.id), "run_id": str(t.run_id), "task_slug": t.task_slug, "model_key": t.model_key, "provider": t.provider, "model": t.model, "is_mock": t.is_mock,
                       "trial_index": t.trial_index, "status": t.status, "final_score": t.final_score, "category": (t.classification or {}).get("category"),
                       "confidence": (t.classification or {}).get("confidence"), "latency_ms": t.latency_ms, "usage": t.usage, "cost_usd": t.cost_usd,
                       "judge_status": (t.judge or {}).get("status"), "judge_score": (t.judge or {}).get("score"),
                       "exec_outcome": ((t.score or {}).get("execution") or {}).get("outcome"), "started_at": t.started_at, "finished_at": t.finished_at})


def _trial_full(t: EvalTrial) -> dict:
    d = _trial_light(t)
    d.update(redact_obj({"params": t.params, "request": t.request, "response_text": t.response_text, "response_meta": t.response_meta, "parse": t.parse, "extracted_code": t.extracted_code,
                         "score": t.score, "classification": t.classification, "judge": t.judge, "error": t.error, "attempts": t.attempts, "worker": t.worker, "exec_job_id": str(t.exec_job_id) if t.exec_job_id else None,
                         "observability_note": "Only observable data is shown: the request sent, the response text, parsing, execution evidence and scoring decisions. Hidden model reasoning is not accessible and is not displayed."}))
    return d


@router.get("/providers")
def providers():
    s = get_settings()
    return {"providers": registry.catalog(), "billable_enabled": s.llm_billable_enabled,
            "note": "Credentials are server-side only and never returned. Billable providers are refused unless LLM_BILLABLE_ENABLED=true and the run is explicitly approved."}


@router.get("/status")
def eval_status(db: Session = Depends(get_db)):
    """Evaluation summary for the Overview and System pages: real counts only."""
    s = get_settings()
    runs = db.execute(select(EvaluationRun.status, func.count()).where(EvaluationRun.kind == RunKind.model_eval.value).group_by(EvaluationRun.status)).all()
    cats: dict[str, int] = {}
    mock = real = 0
    for cls, is_mock, st in db.execute(select(EvalTrial.classification, EvalTrial.is_mock, EvalTrial.status)):
        if st != "completed":
            continue
        c = (cls or {}).get("category") or "unclassified"
        cats[c] = cats.get(c, 0) + 1
        mock, real = (mock + 1, real) if is_mock else (mock, real + 1)
    workers: list[str] = []
    try:
        from app.worker import celery_app
        workers = sorted(w for w in (celery_app.control.inspect(timeout=0.8).ping() or {}) if w.startswith("eval@"))
    except Exception:  # noqa: BLE001
        pass
    last = db.scalar(select(EvaluationRun).where(EvaluationRun.kind == RunKind.model_eval.value).order_by(EvaluationRun.created_at.desc()).limit(1))
    return {"runs_by_status": dict(runs), "runs_total": sum(n for _, n in runs), "trials_by_category": cats, "completed_trials": {"mock": mock, "real": real},
            "workers": workers, "billable_enabled": s.llm_billable_enabled, "model_code_exec_providers": s.model_code_exec_provider_list,
            "providers": [{"id": p["id"], "available": p["available"], "billable": p["billable"], "simulated": p["simulated"]} for p in registry.catalog()],
            "latest_run": {"id": str(last.id), "status": last.status, "created_at": last.created_at, "contains_mock": bool((last.config or {}).get("contains_mock"))} if last else None}


@router.get("/prompts")
def list_prompts(db: Session = Depends(get_db)):
    prompts.ensure_builtin(db)
    return [{"id": str(p.id), "name": p.name, "version": p.version, "response_format": p.response_format, "system": p.system, "template": p.template,
             "content_hash": p.content_hash, "description": p.description} for p in db.scalars(select(PromptTemplate).order_by(PromptTemplate.name, PromptTemplate.version))]


@router.post("/prompts", status_code=201, dependencies=[Depends(require_operator)])
def create_prompt(body: PromptCreate, db: Session = Depends(get_db)):
    if body.response_format not in ("json_files", "fenced_code"):
        raise HTTPException(422, "response_format must be json_files or fenced_code")
    if "{task_id}" not in body.template or "{instructions}" not in body.template:
        raise HTTPException(422, "template must contain {task_id} and {instructions}")
    h = prompts.content_hash(body.system, body.template, body.response_format)
    last = db.scalar(select(PromptTemplate).where(PromptTemplate.name == body.name).order_by(PromptTemplate.version.desc()).limit(1))
    if last and last.content_hash == h:
        return {"id": str(last.id), "name": last.name, "version": last.version, "created": False}
    p = PromptTemplate(name=body.name, version=(last.version + 1 if last else 1), response_format=body.response_format, system=body.system, template=body.template, content_hash=h, description=body.description)
    db.add(p)
    db.commit()
    return {"id": str(p.id), "name": p.name, "version": p.version, "created": True}


@router.get("/configs")
def list_configs(db: Session = Depends(get_db)):
    return [{"id": str(c.id), "name": c.name, "version": c.version, "config": c.config, "content_hash": c.content_hash, "created_at": c.created_at}
            for c in db.scalars(select(EvalConfig).order_by(EvalConfig.name, EvalConfig.version.desc()).limit(200))]


@router.post("/configs", status_code=201, dependencies=[Depends(require_operator)])
def create_config(body: ConfigCreate, db: Session = Depends(get_db)):
    try:
        c = service.save_config(db, body.name, body.config)
    except service.ConfigError as e:
        raise HTTPException(422, detail={"code": "INVALID_CONFIG", "errors": e.errors})
    return {"id": str(c.id), "name": c.name, "version": c.version, "content_hash": c.content_hash}


@router.post("/runs", status_code=202, dependencies=[Depends(require_operator)])
def create_run(body: RunCreate, db: Session = Depends(get_db)):
    version = db.get(BenchmarkVersion, body.version_id)
    if not version:
        raise HTTPException(404, "version not found")
    ref = None
    raw = body.config
    if body.config_id:
        c = db.get(EvalConfig, body.config_id)
        if not c:
            raise HTTPException(404, "config not found")
        raw, ref = c.config, {"id": str(c.id), "name": c.name, "version": c.version, "hash": c.content_hash}
    if raw is None:
        raise HTTPException(422, "config or config_id is required")
    try:
        run, ids = service.create_eval_run(db, version, raw, body.approve_billable, ref)
    except service.ConfigError as e:
        raise HTTPException(422, detail={"code": "INVALID_CONFIG", "errors": e.errors})
    except exec_service.ExecutionBlocked as e:
        raise HTTPException(403, detail={"code": "EXECUTION_NOT_PERMITTED", "message": str(e)})
    except service.ProviderBlocked as e:
        raise HTTPException(403, detail={"code": "PROVIDER_NOT_PERMITTED", "message": str(e)})
    except workspace.IntegrityError as e:
        raise HTTPException(409, detail={"code": "INTEGRITY", "message": str(e)})
    return {**_run_out(db, run), "enqueued": _enqueue(ids)}


@router.get("/runs")
def list_runs(db: Session = Depends(get_db), version_id: uuid.UUID | None = None, limit: int = Query(50, le=200)):
    q = select(EvaluationRun).where(EvaluationRun.kind == RunKind.model_eval.value)
    if version_id:
        q = q.where(EvaluationRun.version_id == version_id)
    return [_run_out(db, r) for r in db.scalars(q.order_by(EvaluationRun.created_at.desc()).limit(limit))]


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, db: Session = Depends(get_db)):
    return _run_out(db, _get_run(db, run_id))


@router.get("/runs/{run_id}/summary")
def run_summary(run_id: uuid.UUID, db: Session = Depends(get_db)):
    r = _get_run(db, run_id)
    return redact_obj({**service.run_aggregate(db, run_id), "run_status": r.status})


@router.get("/runs/{run_id}/trials")
def list_trials(run_id: uuid.UUID, db: Session = Depends(get_db), model_key: str | None = None, task: str | None = None, category: str | None = None,
                status: str | None = None, q: str | None = None, limit: int = Query(500, le=2000), offset: int = 0):
    _get_run(db, run_id)
    stmt = select(EvalTrial).where(EvalTrial.run_id == run_id)
    if model_key: stmt = stmt.where(EvalTrial.model_key == model_key)
    if task: stmt = stmt.where(EvalTrial.task_slug == task)
    if status: stmt = stmt.where(EvalTrial.status == status)
    rows = db.scalars(stmt.order_by(EvalTrial.task_slug, EvalTrial.model_key, EvalTrial.trial_index)).all()
    if category: rows = [t for t in rows if (t.classification or {}).get("category") == category]
    if q: rows = [t for t in rows if q.lower() in ((t.response_text or "") + t.task_slug + t.model).lower()]
    return {"total": len(rows), "items": [_trial_light(t) for t in rows[offset:offset + limit]]}


@router.get("/trials/{trial_id}")
def get_trial(trial_id: uuid.UUID, db: Session = Depends(get_db)):
    t = db.get(EvalTrial, trial_id)
    if not t:
        raise HTTPException(404, "trial not found")
    return _trial_full(t)


@router.get("/trials/{a}/compare/{b}")
def compare(a: uuid.UUID, b: uuid.UUID, db: Session = Depends(get_db)):
    ta, tb = db.get(EvalTrial, a), db.get(EvalTrial, b)
    if not ta or not tb:
        raise HTTPException(404, "trial not found")
    diff = list(difflib.unified_diff((ta.response_text or "").splitlines(), (tb.response_text or "").splitlines(), "a", "b", lineterm="", n=2))[:400]
    sa, sb = ta.final_score, tb.final_score
    return redact_obj({"a": _trial_full(ta), "b": _trial_full(tb), "same_task": ta.task_slug == tb.task_slug and ta.run_id == tb.run_id,
                       "score_delta": None if sa is None or sb is None else round(sb - sa, 4), "response_diff": diff,
                       "category_a": (ta.classification or {}).get("category"), "category_b": (tb.classification or {}).get("category")})


@router.post("/runs/{run_id}/cancel", dependencies=[Depends(require_operator)])
def cancel(run_id: uuid.UUID, db: Session = Depends(get_db)):
    r = _get_run(db, run_id)
    try:
        service.cancel_run(db, r)
    except ValueError as e:
        raise HTTPException(409, str(e))
    return _run_out(db, r)


@router.post("/runs/{run_id}/requeue", dependencies=[Depends(require_operator)])
def requeue(run_id: uuid.UUID, db: Session = Depends(get_db)):
    r = _get_run(db, run_id)
    if r.status not in ("queued", "running"):
        raise HTTPException(409, f"cannot requeue a run in state '{r.status}'")
    ids = service.pending_trial_ids(db, run_id)
    return {"requeued": len(ids), "enqueued": _enqueue(ids)}


@router.get("/runs/{run_id}/report")
def report(run_id: uuid.UUID, download: bool = False, db: Session = Depends(get_db)):
    r = _get_run(db, run_id)
    ver = db.get(BenchmarkVersion, r.version_id)
    bm = db.get(Benchmark, r.benchmark_id)
    trials = db.scalars(select(EvalTrial).where(EvalTrial.run_id == run_id).order_by(EvalTrial.task_slug, EvalTrial.model_key, EvalTrial.trial_index)).all()
    mock = bool((r.config or {}).get("contains_mock"))
    doc = redact_obj({
        "schema": REPORT_SCHEMA, "generated_at": datetime.now(timezone.utc).isoformat(), "contains_mock_results": mock,
        "benchmark": {"id": str(bm.id), "name": bm.name, "version": ver.version, "sha256": ver.sha256},
        "run": {"id": str(r.id), "status": r.status, "created_at": r.created_at, "finished_at": r.finished_at, "config": (r.config or {}).get("eval"),
                "prompt": (r.config or {}).get("prompt"), "config_ref": (r.config or {}).get("config_ref")},
        "aggregate": service.run_aggregate(db, run_id), "trials": [_trial_full(t) for t in trials],
        "caveats": [
            "Scores are deterministic (assertions over sandboxed test results). LLM-judge output, where present, is subjective, advisory and excluded from scores.",
            "Failure categories describe observable behaviour with the stated confidence; they do not assert a reasoning cause. Hidden model reasoning is not accessible.",
            "Generated code ran only inside the Phase 3 sandbox on an allow-listed synthetic benchmark. Docker is not a sufficient boundary for hostile code.",
            *(["This report contains results from the MOCK provider: simulated, deterministic outputs that say nothing about real model quality."] if mock else [])],
    })
    headers = {"Content-Disposition": f'attachment; filename="evaluation-report-{str(run_id)[:8]}.json"'} if download else {}
    return Response(json.dumps(doc, indent=2, default=str), media_type="application/json", headers=headers)
