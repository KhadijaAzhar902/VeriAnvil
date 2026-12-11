"""Phase 5 API: version comparison, baselines & regression, quality gates, analytics. Writes need the operator token (no auth system yet)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.execution import require_operator
from app.core.db import get_db
from app.intel import analytics, gates, regression as reg, reports, versions as vers
from app.llm.redact import redact_obj
from app.models import (Benchmark, BenchmarkVersion, EvalBaseline, EvaluationRun, QualityCheck, QualityPolicy, RegressionReport, RunKind)

router = APIRouter(prefix="/api/v1", tags=["intelligence"])


# ---- version comparison -------------------------------------------------------------------------------------------------
@router.get("/versions/compare")
def compare_versions(base: uuid.UUID, candidate: uuid.UUID, db: Session = Depends(get_db)):
    try:
        return vers.compare_versions(db, base, candidate)
    except vers.CompareError as e:
        raise HTTPException(404 if "not found" in str(e) else 422, str(e))


# ---- baselines ---------------------------------------------------------------------------------------------------------
class BaselineCreate(BaseModel):
    run_id: uuid.UUID
    name: str = Field(min_length=1, max_length=120)
    note: str = Field(default="", max_length=2000)
    make_default: bool = True


def _eval_run(db: Session, run_id: uuid.UUID) -> EvaluationRun:
    r = db.get(EvaluationRun, run_id)
    if not r or r.kind != RunKind.model_eval.value:
        raise HTTPException(404, "evaluation run not found")
    return r


def _baseline_out(b: EvalBaseline, full=False) -> dict:
    m = b.snapshot["meta"]
    scored = sum(1 for t in b.snapshot["trials"] if reg._is_scored(t))
    out = {"id": str(b.id), "name": b.name, "benchmark_id": str(b.benchmark_id), "version_id": str(b.version_id) if b.version_id else None, "run_id": str(b.run_id) if b.run_id else None,
           "is_default": b.is_default, "note": b.note, "created_at": b.created_at.isoformat(), "content_hash": b.content_hash, "version": m.get("version"), "prompt": m.get("prompt"),
           "models": [{"key": k, **v} for k, v in m["models"].items()], "trials": len(b.snapshot["trials"]), "scored_trials": scored,
           "contains_mock": any(v["is_mock"] for v in m["models"].values()), "immutable": True}
    return redact_obj(out)


@router.get("/regression/baselines")
def list_baselines(benchmark_id: uuid.UUID | None = None, db: Session = Depends(get_db)):
    q = select(EvalBaseline).order_by(EvalBaseline.created_at.desc())
    if benchmark_id:
        q = q.where(EvalBaseline.benchmark_id == benchmark_id)
    return [_baseline_out(b) for b in db.scalars(q)]


@router.post("/regression/baselines", status_code=201, dependencies=[Depends(require_operator)])
def create_baseline(body: BaselineCreate, db: Session = Depends(get_db)):
    run = _eval_run(db, body.run_id)
    if run.status != "completed":
        raise HTTPException(409, f"run is '{run.status}'; only completed evaluation runs can become baselines")
    v = db.get(BenchmarkVersion, run.version_id) if run.version_id else None
    ds = reg.dataset_from_run(db, run, v.version if v else None, v.sha256 if v else None)
    if not any(reg._is_scored(t) for t in ds["trials"]):
        raise HTTPException(422, "the run has no scored trials; it cannot serve as a baseline")
    if body.make_default:
        for o in db.scalars(select(EvalBaseline).where(EvalBaseline.benchmark_id == run.benchmark_id, EvalBaseline.is_default.is_(True))):
            o.is_default = False
    b = EvalBaseline(name=body.name.strip(), benchmark_id=run.benchmark_id, version_id=run.version_id, run_id=run.id, is_default=body.make_default, note=body.note,
                     snapshot=ds, content_hash=reg.content_hash(ds))
    db.add(b)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"a baseline named '{body.name}' already exists for this benchmark (baselines are immutable)")
    return _baseline_out(b)


@router.post("/regression/baselines/{baseline_id}/default", dependencies=[Depends(require_operator)])
def set_default(baseline_id: uuid.UUID, db: Session = Depends(get_db)):
    b = db.get(EvalBaseline, baseline_id)
    if not b:
        raise HTTPException(404, "baseline not found")
    for o in db.scalars(select(EvalBaseline).where(EvalBaseline.benchmark_id == b.benchmark_id, EvalBaseline.is_default.is_(True))):
        o.is_default = False
    b.is_default = True  # the pointer is the only mutable field; the snapshot never changes
    db.commit()
    return _baseline_out(b)


# ---- regression comparison -----------------------------------------------------------------------------------------------
class CompareBody(BaseModel):
    candidate_run_id: uuid.UUID
    baseline_id: uuid.UUID | None = None
    base_run_id: uuid.UUID | None = None
    thresholds: dict | None = None
    pairs: list[dict] | None = None


def _compare(db: Session, body: CompareBody) -> tuple[dict, EvaluationRun, EvalBaseline | None, EvaluationRun | None]:
    if bool(body.baseline_id) == bool(body.base_run_id):
        raise HTTPException(422, "give exactly one of baseline_id or base_run_id")
    cand = _eval_run(db, body.candidate_run_id)
    cv = db.get(BenchmarkVersion, cand.version_id) if cand.version_id else None
    cd = reg.dataset_from_run(db, cand, cv.version if cv else None, cv.sha256 if cv else None)
    base_row = base_run = None
    if body.baseline_id:
        base_row = db.get(EvalBaseline, body.baseline_id)
        if not base_row:
            raise HTTPException(404, "baseline not found")
        bd = base_row.snapshot
    else:
        base_run = _eval_run(db, body.base_run_id)
        bv = db.get(BenchmarkVersion, base_run.version_id) if base_run.version_id else None
        bd = reg.dataset_from_run(db, base_run, bv.version if bv else None, bv.sha256 if bv else None)
    try:
        res = reg.compare_datasets(bd, cd, body.thresholds, body.pairs)
    except reg.RegressionError as e:
        raise HTTPException(422, str(e))
    res["contains_mock"] = any(m["is_mock"] for m in list(bd["meta"]["models"].values()) + list(cd["meta"]["models"].values()))
    res["baseline"] = _baseline_out(base_row) if base_row else None
    return res, cand, base_row, base_run


@router.post("/regression/compare", dependencies=[Depends(require_operator)])
def compare(body: CompareBody, db: Session = Depends(get_db)):
    res, cand, base_row, base_run = _compare(db, body)
    s = res["summary"]
    row = RegressionReport(benchmark_id=cand.benchmark_id, candidate_run_id=cand.id, baseline_id=base_row.id if base_row else None, base_run_id=base_run.id if base_run else None,
                           comparable=res["compatibility"]["comparable"], regressions=s.get("regressions", 0), improvements=s.get("improvements", 0), result=redact_obj(res))
    db.add(row)
    db.commit()
    return {"id": str(row.id), **res}


@router.get("/regression/reports")
def list_reports(benchmark_id: uuid.UUID | None = None, limit: int = Query(50, le=200), db: Session = Depends(get_db)):
    q = select(RegressionReport).order_by(RegressionReport.created_at.desc()).limit(limit)
    if benchmark_id:
        q = q.where(RegressionReport.benchmark_id == benchmark_id)
    return [{"id": str(r.id), "created_at": r.created_at, "benchmark_id": str(r.benchmark_id), "candidate_run_id": str(r.candidate_run_id) if r.candidate_run_id else None,
             "baseline_id": str(r.baseline_id) if r.baseline_id else None, "comparable": r.comparable, "regressions": r.regressions, "improvements": r.improvements,
             "verdict": r.result.get("verdict"), "contains_mock": r.result.get("contains_mock")} for r in db.scalars(q)]


def _report_row(db: Session, rid: uuid.UUID) -> RegressionReport:
    r = db.get(RegressionReport, rid)
    if not r:
        raise HTTPException(404, "regression report not found")
    return r


@router.get("/regression/reports/{report_id}")
def get_report(report_id: uuid.UUID, db: Session = Depends(get_db)):
    r = _report_row(db, report_id)
    return {"id": str(r.id), "created_at": r.created_at, **r.result}


def _respond(fmt: str, name: str, payload: dict, html_fn, rows_fn=None):
    if fmt == "html":
        return Response(html_fn(payload), media_type="text/html; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}.html"'})
    if fmt == "csv":
        if rows_fn is None:
            raise HTTPException(422, "csv is not available for this report")
        return Response(reports.to_csv(rows_fn(payload)), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})
    if fmt == "json":
        return Response(json.dumps(payload, indent=2, default=str), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}.json"'})
    raise HTTPException(422, "format must be json, csv or html")


def _regression_rows(rep: dict) -> list[dict]:
    return [{"model": f"{p['provider']}/{p['model']}", "task": r["task"], "status": r["status"], "baseline_mean": (r["base"] or {}).get("mean"), "candidate_mean": (r["candidate"] or {}).get("mean"),
             "delta": r["delta"], "baseline_n": (r["base"] or {}).get("n_scored"), "candidate_n": (r["candidate"] or {}).get("n_scored"), "reason": r.get("reason"), "confidence": r.get("confidence")}
            for p in rep["pairs"] if p["comparable"] for r in p["tasks"]]


@router.get("/regression/reports/{report_id}/report")
def report_download(report_id: uuid.UUID, format: str = "json", db: Session = Depends(get_db)):
    r = _report_row(db, report_id)
    return _respond(format, f"evalforge-regression-{str(r.id)[:8]}", {"id": str(r.id), "created_at": r.created_at.isoformat(), **r.result}, reports.regression_html, _regression_rows)


# ---- quality gates -----------------------------------------------------------------------------------------------------
class PolicyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9._-]+$")
    config: dict


class CheckBody(BaseModel):
    version_id: uuid.UUID | None = None
    benchmark: str | None = None      # slug or id, with `version` (label)
    version: str | None = None
    eval_run_id: uuid.UUID | None = None
    baseline_id: uuid.UUID | None = None
    policy_id: uuid.UUID | None = None
    policy_name: str | None = None
    policy_version: int | None = None
    policy: dict | None = None        # inline, ad-hoc (recorded as policy "inline")
    record: bool = True


def _policy_out(p: QualityPolicy) -> dict:
    return {"id": str(p.id), "name": p.name, "version": p.version, "config": p.config, "content_hash": p.content_hash, "created_at": p.created_at}


@router.get("/quality/policies")
def list_policies(db: Session = Depends(get_db)):
    gates.ensure_builtin(db)
    return [_policy_out(p) for p in db.scalars(select(QualityPolicy).order_by(QualityPolicy.name, QualityPolicy.version))]


@router.post("/quality/policies", status_code=201, dependencies=[Depends(require_operator)])
def create_policy(body: PolicyCreate, db: Session = Depends(get_db)):
    try:
        return _policy_out(gates.save_policy(db, body.name, body.config))
    except gates.PolicyError as e:
        raise HTTPException(422, detail={"code": "INVALID_POLICY", "errors": e.errors})


def _resolve_version(db: Session, body: CheckBody) -> BenchmarkVersion:
    if body.version_id:
        v = db.get(BenchmarkVersion, body.version_id)
    elif body.benchmark and body.version:
        b = None
        try:
            b = db.get(Benchmark, uuid.UUID(body.benchmark))
        except ValueError:
            pass
        b = b or db.scalar(select(Benchmark).where(Benchmark.slug == body.benchmark))
        if not b:
            raise HTTPException(404, f"benchmark '{body.benchmark}' not found")
        v = db.scalar(select(BenchmarkVersion).where(BenchmarkVersion.benchmark_id == b.id, BenchmarkVersion.version == body.version).order_by(BenchmarkVersion.created_at.desc()).limit(1))
    else:
        raise HTTPException(422, "give version_id, or benchmark and version")
    if not v:
        raise HTTPException(404, "version not found")
    return v


@router.post("/quality/check", dependencies=[Depends(require_operator)])
def run_check(body: CheckBody, db: Session = Depends(get_db)):
    v = _resolve_version(db, body)
    gates.ensure_builtin(db)
    pol_meta = {"name": "inline", "version": None, "hash": None}
    if body.policy is not None:
        try:
            cfg = gates.normalize_policy(body.policy)
        except gates.PolicyError as e:
            raise HTTPException(422, detail={"code": "INVALID_POLICY", "errors": e.errors})
        pol_meta["hash"] = gates.policy_hash(cfg)
    else:
        q = select(QualityPolicy)
        if body.policy_id:
            q = q.where(QualityPolicy.id == body.policy_id)
        elif body.policy_name:
            q = q.where(QualityPolicy.name == body.policy_name)
            q = q.where(QualityPolicy.version == body.policy_version) if body.policy_version else q.order_by(QualityPolicy.version.desc())
        else:
            raise HTTPException(422, "give policy, policy_id or policy_name")
        p = db.scalar(q.limit(1))
        if not p:
            raise HTTPException(404, "policy not found")
        cfg, pol_meta = p.config, {"name": p.name, "version": p.version, "hash": p.content_hash}
    if body.eval_run_id:
        er = _eval_run(db, body.eval_run_id)
        if er.version_id != v.id:
            raise HTTPException(422, "the evaluation run belongs to a different benchmark version")
        if er.status != "completed":
            raise HTTPException(409, f"evaluation run is '{er.status}'")
    else:
        er = vers.latest_run(db, v.id, RunKind.model_eval.value)
    if body.baseline_id:
        bl = db.get(EvalBaseline, body.baseline_id)
        if not bl:
            raise HTTPException(404, "baseline not found")
    else:
        bl = db.scalar(select(EvalBaseline).where(EvalBaseline.benchmark_id == v.benchmark_id, EvalBaseline.is_default.is_(True)).limit(1))
    ctx = gates.build_context(db, v, er, bl)
    res = gates.evaluate(ctx, cfg)
    ds = ctx["dataset"]
    res.update(policy=pol_meta, benchmark_id=str(v.benchmark_id), version={"id": str(v.id), "version": v.version, "sha256": v.sha256}, eval_run_id=str(er.id) if er else None,
               baseline_id=str(bl.id) if bl else None, contains_mock=bool(ds and any(m["is_mock"] for m in ds["meta"]["models"].values())),
               static_run_id=str(ctx["qc"].id) if ctx["qc"] else None, runtime_run_id=str(ctx["runtime"].id) if ctx["runtime"] else None,
               regression=(ctx.get("regression_result") or {}).get("summary"), regression_verdict=(ctx.get("regression_result") or {}).get("verdict"))
    res = redact_obj(res)
    if body.record:
        row = QualityCheck(benchmark_id=v.benchmark_id, version_id=v.id, eval_run_id=er.id if er else None, baseline_id=bl.id if bl else None, policy_name=pol_meta["name"],
                           policy_version=pol_meta["version"], decision=res["decision"], result=res)
        db.add(row)
        db.commit()
        res["id"] = str(row.id)
    return res


@router.get("/quality/checks")
def list_checks(benchmark_id: uuid.UUID | None = None, limit: int = Query(50, le=200), db: Session = Depends(get_db)):
    q = select(QualityCheck).order_by(QualityCheck.created_at.desc()).limit(limit)
    if benchmark_id:
        q = q.where(QualityCheck.benchmark_id == benchmark_id)
    return [{"id": str(c.id), "created_at": c.created_at, "decision": c.decision, "policy": c.policy_name, "policy_version": c.policy_version, "version": c.result.get("version"),
             "counts": c.result.get("counts"), "summary": c.result.get("summary"), "contains_mock": c.result.get("contains_mock"), "benchmark_id": str(c.benchmark_id)} for c in db.scalars(q)]


@router.get("/quality/checks/{check_id}")
def get_check(check_id: uuid.UUID, db: Session = Depends(get_db)):
    c = db.get(QualityCheck, check_id)
    if not c:
        raise HTTPException(404, "check not found")
    return {"id": str(c.id), "created_at": c.created_at, **c.result}


@router.get("/quality/checks/{check_id}/report")
def check_report(check_id: uuid.UUID, format: str = "json", db: Session = Depends(get_db)):
    c = db.get(QualityCheck, check_id)
    if not c:
        raise HTTPException(404, "check not found")
    payload = {"id": str(c.id), "created_at": c.created_at.isoformat(), **c.result}
    return _respond(format, f"evalforge-gate-{str(c.id)[:8]}", payload, reports.check_html,
                    lambda p: [{"check": k["id"], "status": k["status"], "observed": k["observed"], "threshold": k["threshold"], "message": k["message"]} for k in p["checks"]])


# ---- analytics ---------------------------------------------------------------------------------------------------------
def _filters(benchmark_id: uuid.UUID | None = None, version_id: uuid.UUID | None = None, provider: str | None = None, model: str | None = None,
             date_from: datetime | None = None, date_to: datetime | None = None) -> analytics.Filters:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "date_from must not be after date_to")
    return analytics.Filters(benchmark_id, version_id, provider, model, date_from, date_to)


@router.get("/analytics/summary")
def analytics_summary(f: analytics.Filters = Depends(_filters), db: Session = Depends(get_db)):
    return analytics.summary(db, f)


@router.get("/analytics/report")
def analytics_report(format: str = "json", section: str | None = None, f: analytics.Filters = Depends(_filters), db: Session = Depends(get_db)):
    if format == "csv":
        if section not in analytics.SECTIONS:
            raise HTTPException(422, f"csv needs section= one of {sorted(analytics.SECTIONS)}")
        rows = reports.section_rows(section, analytics.SECTIONS[section](db, f))
        return Response(reports.to_csv(rows), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="evalforge-analytics-{section}.csv"'})
    return _respond(format, "evalforge-analytics", analytics.summary(db, f), reports.analytics_html)


@router.get("/analytics/{section}")
def analytics_section(section: str, f: analytics.Filters = Depends(_filters), db: Session = Depends(get_db)):
    if section not in analytics.SECTIONS:
        raise HTTPException(404, f"unknown section; one of {sorted(analytics.SECTIONS)}")
    return {"filters": f.echo(), **analytics.SECTIONS[section](db, f)}
