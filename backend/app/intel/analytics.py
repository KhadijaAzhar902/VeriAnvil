"""Backend-powered analytics. Every number is computed from stored runs, trials, findings and comparisons; nothing is estimated.
Filters: benchmark_id, version_id, provider, model, date_from, date_to (applied to the creation time of the run)."""
from __future__ import annotations

import json
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from statistics import mean

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.intel import regression as reg
from app.intel.versions import diff_findings, latest_run
from app.models import (Benchmark, BenchmarkVersion, EvalTrial, EvaluationRun, ExecutionResult, Finding, QualityCheck, RegressionReport, RunKind)


@dataclass
class Filters:
    benchmark_id: uuid.UUID | None = None
    version_id: uuid.UUID | None = None
    provider: str | None = None
    model: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None

    def echo(self) -> dict:
        return {k: (v.isoformat() if isinstance(v, datetime) else str(v) if v else None) for k, v in self.__dict__.items()}


def _utc(d: datetime | None) -> datetime | None:
    if d is not None and d.tzinfo is None:
        return d.replace(tzinfo=timezone.utc)
    return d


def _in_range(ts: datetime | None, f: Filters) -> bool:
    ts = _utc(ts)
    if ts is None:
        return True
    return (f.date_from is None or ts >= _utc(f.date_from)) and (f.date_to is None or ts <= _utc(f.date_to))


def _runs(db: Session, f: Filters, kind: str, completed_only=True) -> list[EvaluationRun]:
    q = select(EvaluationRun).where(EvaluationRun.kind == kind)
    if completed_only:
        q = q.where(EvaluationRun.status == "completed")
    if f.benchmark_id:
        q = q.where(EvaluationRun.benchmark_id == f.benchmark_id)
    if f.version_id:
        q = q.where(EvaluationRun.version_id == f.version_id)
    return [r for r in db.scalars(q.order_by(EvaluationRun.created_at)) if _in_range(r.created_at, f)]


def _trials(db: Session, run_ids: list, f: Filters) -> list[EvalTrial]:
    if not run_ids:
        return []
    q = select(EvalTrial).where(EvalTrial.run_id.in_(run_ids))
    if f.provider:
        q = q.where(EvalTrial.provider == f.provider)
    if f.model:
        q = q.where(EvalTrial.model == f.model)
    return list(db.scalars(q))


def _iso(d) -> str | None:
    return _utc(d).isoformat() if d else None


def _summ(ts: list[EvalTrial]) -> dict:
    done = [t for t in ts if t.status == "completed"]
    scored = [t for t in done if t.final_score is not None and (t.classification or {}).get("category") not in reg.EXCLUDED_CATEGORIES]
    lat = [t.latency_ms for t in done if t.latency_ms is not None]
    use = [t.usage for t in done if t.usage]
    return {"n_trials": len(ts), "n_completed": len(done), "n_scored": len(scored),
            "mean_score": round(mean(t.final_score for t in scored), 4) if scored else None,
            "pass_rate": round(sum(1 for t in scored if (t.classification or {}).get("category") == "passed") / len(scored), 4) if scored else None,
            "latency_p50_ms": reg._pct(lat, .5), "latency_p95_ms": reg._pct(lat, .95),
            "tokens_in": sum(u["input_tokens"] for u in use), "tokens_out": sum(u["output_tokens"] for u in use), "trials_missing_usage": len(done) - len(use)}


# ---- sections -----------------------------------------------------------------------------------------------------------
def quality_over_time(db: Session, f: Filters) -> dict:
    q = select(BenchmarkVersion)
    if f.benchmark_id:
        q = q.where(BenchmarkVersion.benchmark_id == f.benchmark_id)
    if f.version_id:
        q = q.where(BenchmarkVersion.id == f.version_id)
    names = {b.id: b.name for b in db.scalars(select(Benchmark))}
    points = []
    for v in db.scalars(q.order_by(BenchmarkVersion.created_at)):
        if not _in_range(v.created_at, f):
            continue
        qc = latest_run(db, v.id, RunKind.qc.value)
        sev = Counter(x.severity for x in db.scalars(select(Finding).where(Finding.run_id == qc.id))) if qc else {}
        rt = latest_run(db, v.id, RunKind.oracle.value)
        points.append({"benchmark_id": str(v.benchmark_id), "benchmark": names.get(v.benchmark_id), "version_id": str(v.id), "version": v.version, "at": _iso(v.created_at),
                       "tasks": v.task_count, "static_verdict": qc.verdict if qc else None, "findings": dict(sev) if qc else None, "findings_total": sum(sev.values()) if qc else None,
                       "runtime_verdict": rt.verdict if rt else None})
    return {"points": points}


def model_trends(db: Session, f: Filters) -> dict:
    runs = _runs(db, f, RunKind.model_eval.value)
    by_run = defaultdict(list)
    for t in _trials(db, [r.id for r in runs], f):
        by_run[t.run_id].append(t)
    series: dict[str, dict] = {}
    for r in runs:
        groups = defaultdict(list)
        for t in by_run.get(r.id, []):
            groups[(t.provider, t.model, json.dumps(t.params, sort_keys=True))].append(t)
        for (prov, model, params), ts in groups.items():
            key = f"{prov}/{model}"
            s = series.setdefault(key, {"key": key, "provider": prov, "model": model, "is_mock": any(t.is_mock for t in ts), "points": []})
            s["points"].append({"run_id": str(r.id), "at": _iso(r.finished_at or r.created_at), "params": json.loads(params), **_summ(ts)})
    return {"series": sorted(series.values(), key=lambda s: s["key"])}


def failure_distribution(db: Session, f: Filters) -> dict:
    runs = _runs(db, f, RunKind.model_eval.value)
    ts = _trials(db, [r.id for r in runs], f)
    total, by_model, by_day = Counter(), defaultdict(Counter), defaultdict(Counter)
    for t in ts:
        if t.status != "completed":
            continue
        c = (t.classification or {}).get("category") or "unclassified"
        total[c] += 1
        by_model[f"{t.provider}/{t.model}"][c] += 1
        by_day[(_utc(t.finished_at) or _utc(t.created_at)).date().isoformat()][c] += 1
    return {"total": dict(total), "by_model": {k: dict(v) for k, v in sorted(by_model.items())}, "by_day": {k: dict(v) for k, v in sorted(by_day.items())},
            "trials_considered": sum(total.values())}


def regression_frequency(db: Session, f: Filters) -> dict:
    q = select(RegressionReport)
    if f.benchmark_id:
        q = q.where(RegressionReport.benchmark_id == f.benchmark_id)
    rows = [r for r in db.scalars(q.order_by(RegressionReport.created_at)) if _in_range(r.created_at, f)]
    pts = [{"report_id": str(r.id), "at": _iso(r.created_at), "comparable": r.comparable, "regressions": r.regressions, "improvements": r.improvements,
            "verdict": (r.result or {}).get("verdict")} for r in rows]
    cq = select(QualityCheck)
    if f.benchmark_id:
        cq = cq.where(QualityCheck.benchmark_id == f.benchmark_id)
    checks = [c for c in db.scalars(cq.order_by(QualityCheck.created_at)) if _in_range(c.created_at, f)]
    return {"comparisons": pts, "total": len(pts), "with_regression": sum(1 for p in pts if p["regressions"] or p["verdict"] == "regression"),
            "incomparable": sum(1 for p in pts if not p["comparable"]),
            "gate_decisions": dict(Counter(c.decision for c in checks)),
            "gates": [{"check_id": str(c.id), "at": _iso(c.created_at), "decision": c.decision, "policy": c.policy_name, "policy_version": c.policy_version, "benchmark_id": str(c.benchmark_id)} for c in checks]}


def finding_history(db: Session, f: Filters) -> dict:
    out = []
    q = select(Benchmark)
    if f.benchmark_id:
        q = q.where(Benchmark.id == f.benchmark_id)
    for b in db.scalars(q):
        vs = list(db.scalars(select(BenchmarkVersion).where(BenchmarkVersion.benchmark_id == b.id).order_by(BenchmarkVersion.created_at)))
        prev = None
        steps = []
        for v in vs:
            qc = latest_run(db, v.id, RunKind.qc.value)
            if qc is None:
                continue
            cur = {x.fingerprint: {"fingerprint": x.fingerprint, "rule_id": x.rule_id, "severity": x.severity, "task": x.task_slug, "file": x.file_path}
                   for x in db.scalars(select(Finding).where(Finding.run_id == qc.id))}
            if prev is not None and _in_range(v.created_at, f):
                d = diff_findings(prev[1], cur)
                steps.append({"from": prev[0].version, "to": v.version, "at": _iso(v.created_at), "new": len(d["new"]), "resolved": len(d["resolved"]),
                              "unchanged": len(d["unchanged"]), "severity_changed": len(d["severity_changed"]), "open_after": len(cur),
                              "resolved_rules": sorted({x["rule_id"] for x in d["resolved"]}), "new_rules": sorted({x["rule_id"] for x in d["new"]})})
            prev = (v, cur)
        if steps:
            out.append({"benchmark_id": str(b.id), "benchmark": b.name, "steps": steps})
    return {"benchmarks": out}


def resources(db: Session, f: Filters) -> dict:
    runs = _runs(db, f, RunKind.model_eval.value)
    pts = []
    for r in runs:
        ts = _trials(db, [r.id], f)
        if (f.provider or f.model) and not ts:
            continue  # the run has no trials from the selected provider/model
        jobs = list(db.scalars(select(ExecutionResult).where(ExecutionResult.run_id == r.id, ExecutionResult.phase == "model")))
        dur = (_utc(r.finished_at) - _utc(r.started_at)).total_seconds() if r.finished_at and r.started_at else None
        dj = [j.duration_ms for j in jobs if j.duration_ms is not None]
        pm = [j.peak_memory_mb for j in jobs if j.peak_memory_mb is not None]
        s = _summ(ts)
        pts.append({"run_id": str(r.id), "at": _iso(r.created_at), "wall_clock_s": round(dur, 3) if dur is not None else None, "trials": len(ts),
                    "trials_per_minute": round(len(ts) / dur * 60, 2) if dur else None, "sandbox_jobs": len(jobs),
                    "sandbox_time_s": round(sum(dj) / 1000, 3) if dj else None, "sandbox_peak_memory_mb": max(pm) if pm else None,
                    "model_latency_total_s": round(sum(t.latency_ms for t in ts if t.latency_ms) / 1000, 3), "tokens_in": s["tokens_in"], "tokens_out": s["tokens_out"],
                    "contains_mock": bool((r.config or {}).get("contains_mock"))})
    oracle = []
    for r in _runs(db, f, RunKind.oracle.value):
        jobs = list(db.scalars(select(ExecutionResult).where(ExecutionResult.run_id == r.id)))
        dur = (_utc(r.finished_at) - _utc(r.started_at)).total_seconds() if r.finished_at and r.started_at else None
        pm = [j.peak_memory_mb for j in jobs if j.peak_memory_mb is not None]
        oracle.append({"run_id": str(r.id), "at": _iso(r.created_at), "wall_clock_s": round(dur, 3) if dur is not None else None, "jobs": len(jobs),
                       "sandbox_time_s": round(sum(j.duration_ms or 0 for j in jobs) / 1000, 3), "peak_memory_mb": max(pm) if pm else None})
    return {"evaluations": pts, "validations": oracle}


def config_comparison(db: Session, f: Filters) -> dict:
    runs = {r.id: r for r in _runs(db, f, RunKind.model_eval.value)}
    groups = defaultdict(list)
    for t in _trials(db, list(runs), f):
        pr = (runs[t.run_id].config or {}).get("prompt") or {}
        groups[(t.provider, t.model, json.dumps(t.params, sort_keys=True), f"{pr.get('name')}@v{pr.get('version')}")].append(t)
    out = []
    for (prov, model, params, prompt), ts in groups.items():
        out.append({"provider": prov, "model": model, "params": json.loads(params), "prompt": prompt, "is_mock": any(t.is_mock for t in ts),
                    "runs": len({t.run_id for t in ts}), **_summ(ts)})
    out.sort(key=lambda r: (-(r["mean_score"] if r["mean_score"] is not None else -1), r["model"]))
    return {"configs": out}


def summary(db: Session, f: Filters) -> dict:
    return {"schema": "evalforge.analytics/1", "generated_at": datetime.now(timezone.utc).isoformat(), "filters": f.echo(),
            "quality": quality_over_time(db, f), "models": model_trends(db, f), "failures": failure_distribution(db, f), "regressions": regression_frequency(db, f),
            "findings": finding_history(db, f), "resources": resources(db, f), "configs": config_comparison(db, f)}


SECTIONS = {"quality": quality_over_time, "models": model_trends, "failures": failure_distribution, "regressions": regression_frequency,
            "findings": finding_history, "resources": resources, "configs": config_comparison}
