"""Evaluation lifecycle: create runs, call models (eval worker), execute candidates (Phase 3 sandbox), score, classify, finalize."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import socket
import uuid
from datetime import timedelta
from typing import Callable

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.evaluation import aggregate as agg, classify as cls, extract, judge as judge_mod, prompts, scoring
from app.execution import service as exec_service, trust, workspace
from app.ingest.manifest import parse_manifest_lenient
from app.ingest.package import PackageView
from app.ingest.service import storage_path
from app.llm import registry
from app.llm.base import LLMRequest, Message, ProviderError
from app.llm.redact import redact, redact_obj
from app.llm.retry import call_with_retry
from app.models import (
    Benchmark, BenchmarkVersion, EvalConfig, EvalTrial, EvaluationRun, ExecutionResult, PromptTemplate, RunKind, Task, utcnow,
)

log = logging.getLogger(__name__)
WORKER = f"{socket.gethostname()}:{os.getpid()}"
TERMINAL = ("completed", "failed", "cancelled")


class ConfigError(Exception):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


class ProviderBlocked(Exception):
    pass


class Deferred(Exception):
    pass


class TransientEvalError(Exception):
    pass


# ---- configuration --------------------------------------------------------------------------------------------------
def normalize_config(raw: dict) -> dict:
    errs: list[str] = []
    s = get_settings()
    models = []
    if not isinstance(raw.get("models"), list) or not raw["models"]:
        errs.append("models must be a non-empty list")
    for i, m in enumerate(raw.get("models") or []):
        if not isinstance(m, dict) or m.get("provider") not in registry.PROVIDER_IDS or not isinstance(m.get("model"), str) or not m["model"].strip():
            errs.append(f"models[{i}]: needs provider (one of {registry.PROVIDER_IDS}) and model")
            continue
        p = m.get("params") or {}
        t, mt, tp, sd = p.get("temperature", 0.0), p.get("max_tokens", 2048), p.get("top_p"), p.get("seed")
        if not isinstance(t, (int, float)) or isinstance(t, bool) or not 0 <= t <= 2: errs.append(f"models[{i}].params.temperature must be in [0, 2]")
        if not isinstance(mt, int) or isinstance(mt, bool) or not 16 <= mt <= 8192: errs.append(f"models[{i}].params.max_tokens must be an integer in [16, 8192]")
        if tp is not None and (not isinstance(tp, (int, float)) or not 0 < tp <= 1): errs.append(f"models[{i}].params.top_p must be in (0, 1]")
        if sd is not None and (not isinstance(sd, int) or isinstance(sd, bool)): errs.append(f"models[{i}].params.seed must be an integer")
        models.append({"provider": m["provider"], "model": m["model"].strip(), "params": {"temperature": t, "max_tokens": mt, **({"top_p": tp} if tp is not None else {}), **({"seed": sd} if sd is not None else {})}})
    trials = raw.get("trials", 1)
    if not isinstance(trials, int) or isinstance(trials, bool) or not 1 <= trials <= 20:
        errs.append("trials must be an integer in [1, 20]")
    assertions = raw.get("assertions") or scoring.DEFAULT_ASSERTIONS
    errs += scoring.validate_assertions(assertions)
    pr = raw.get("prompt") or {"name": "code-solution", "version": 1}
    if not isinstance(pr.get("name"), str) or not isinstance(pr.get("version"), int):
        errs.append("prompt must be {name, version}")
    jd = raw.get("judge")
    if jd is not None and (not isinstance(jd, dict) or jd.get("provider") not in registry.PROVIDER_IDS or not jd.get("model")):
        errs.append("judge must be {provider, model} or null")
    to, mr = raw.get("timeout_s", s.llm_request_timeout_s), raw.get("max_retries", s.llm_max_retries)
    if not isinstance(to, (int, float)) or not 5 <= to <= 300: errs.append("timeout_s must be in [5, 300]")
    if not isinstance(mr, int) or not 0 <= mr <= 5: errs.append("max_retries must be an integer in [0, 5]")
    tasks = raw.get("tasks")
    if tasks is not None and (not isinstance(tasks, list) or not all(isinstance(x, str) for x in tasks)): errs.append("tasks must be a list of task ids or null")
    if len({(m["provider"], m["model"], json.dumps(m["params"], sort_keys=True)) for m in models}) != len(models) and models:
        errs.append("duplicate model configurations")
    if errs:
        raise ConfigError(errs)
    return {"prompt": {"name": pr["name"], "version": pr["version"]}, "models": models, "trials": trials, "tasks": tasks, "assertions": assertions,
            "judge": {"provider": jd["provider"], "model": jd["model"]} if jd else None, "timeout_s": to, "max_retries": mr}


def config_hash(cfg: dict) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()


def save_config(db: Session, name: str, raw: dict) -> EvalConfig:
    cfg = normalize_config(raw)
    h = config_hash(cfg)
    last = db.scalar(select(EvalConfig).where(EvalConfig.name == name).order_by(EvalConfig.version.desc()).limit(1))
    if last and last.content_hash == h:
        return last  # identical content => same immutable version
    row = EvalConfig(name=name, version=(last.version + 1 if last else 1), config=cfg, content_hash=h)
    db.add(row)
    db.commit()
    return row


def model_key(m: dict, idx: int) -> str:
    return f"{m['provider']}/{m['model']}#{idx}"


def _norm_code(s: str) -> str:
    return re.sub(r"\s+", "", re.sub(r"#.*", "", s or ""))


def task_info(path, plans: dict) -> dict:
    out = {}
    with PackageView(path) as pkg:
        lm = parse_manifest_lenient(json.loads(pkg.read("manifest.json") or b"null"))
        for _, _, spec in lm.tasks:
            if spec is None or spec.id not in plans:
                continue
            rub = []
            if spec.rubric and (txt := pkg.text(spec.rubric)):
                try:
                    rub = json.loads(txt).get("criteria", [])
                except ValueError:
                    pass
            ref = pkg.text(spec.reference_solution) if spec.reference_solution else None
            out[spec.id] = {"instructions": pkg.text(spec.instructions) or "", "rubric": rub, "ref_hash": hashlib.sha256(_norm_code(ref).encode()).hexdigest() if ref else None,
                            "filename": (spec.reference_solution or "solution.py").rsplit("/", 1)[-1]}
    return out


# ---- run creation -------------------------------------------------------------------------------------------------
def create_eval_run(db: Session, version: BenchmarkVersion, raw_cfg: dict, approved: bool, config_ref: dict | None = None) -> tuple[EvaluationRun, list[uuid.UUID]]:
    s = get_settings()
    if (why := trust.block_reason(version.sha256)):
        raise exec_service.ExecutionBlocked(why)
    cfg = normalize_config(raw_cfg)
    for who, pid in [(f"models[{i}]", m["provider"]) for i, m in enumerate(cfg["models"])] + ([("judge", cfg["judge"]["provider"])] if cfg["judge"] else []):
        if (r := registry.block_reason(pid, approved)):
            raise ProviderBlocked(f"{who}: {r}")
    allowed = s.model_code_exec_provider_list
    for i, m in enumerate(cfg["models"]):
        if m["provider"] not in allowed:  # generated code is only executed for predefined (mock) outputs until stronger isolation exists
            raise exec_service.ExecutionBlocked(
                f"models[{i}]: executing code generated by provider '{m['provider']}' is not permitted (MODEL_CODE_EXEC_PROVIDERS={','.join(allowed) or 'none'}); "
                "only predefined mock outputs run in the sandbox until stronger isolation is implemented")
    prompts.ensure_builtin(db)
    pt = db.scalar(select(PromptTemplate).where(PromptTemplate.name == cfg["prompt"]["name"], PromptTemplate.version == cfg["prompt"]["version"]))
    if pt is None:
        raise ConfigError([f"prompt {cfg['prompt']['name']} v{cfg['prompt']['version']} does not exist"])
    path = storage_path(version.sha256)
    workspace.verify_archive(path, version.sha256)
    plans, _ = exec_service.build_plans(path, 1)
    info = task_info(path, plans)
    wanted = cfg["tasks"] or list(plans)
    unknown = [t for t in wanted if t not in plans]
    if unknown:
        raise ConfigError([f"unknown tasks: {unknown}"])
    runnable = [t for t in wanted if not plans[t]["problems"]]
    skipped = {t: plans[t]["problems"] for t in wanted if plans[t]["problems"]}
    if not runnable:
        raise ConfigError(["no runnable tasks (all have configuration problems)", *[f"{t}: {'; '.join(p)}" for t, p in skipped.items()]])
    n = len(runnable) * len(cfg["models"]) * cfg["trials"]
    if n > s.eval_max_trials_per_run:
        raise ConfigError([f"{n} trials exceed the per-run limit of {s.eval_max_trials_per_run}"])
    slug_to_task = {t.slug: t.id for t in db.scalars(select(Task).where(Task.version_id == version.id))}
    run = EvaluationRun(benchmark_id=version.benchmark_id, version_id=version.id, kind=RunKind.model_eval.value, status="queued", progress_total=n,
                        config={"eval": cfg, "plans": plans, "tasks_info": info, "skipped_tasks": skipped, "approved_billable": approved, "config_ref": config_ref,
                                "contains_mock": any(m["provider"] == "mock" for m in cfg["models"]) or bool(cfg["judge"] and cfg["judge"]["provider"] == "mock"),
                                "prompt": {"name": pt.name, "version": pt.version, "hash": pt.content_hash, "format": pt.response_format, "system": pt.system, "template": pt.template}})
    db.add(run)
    db.flush()
    ids = []
    for slug in runnable:
        msgs = prompts.render(pt, slug, info[slug]["instructions"])
        for mi, m in enumerate(cfg["models"]):
            for ti in range(cfg["trials"]):
                t = EvalTrial(run_id=run.id, task_id=slug_to_task.get(slug), task_slug=slug, model_key=model_key(m, mi), provider=m["provider"], model=m["model"],
                              is_mock=registry.build(m["provider"]).simulated, trial_index=ti, status="queued", params=m["params"],
                              request={"messages": msgs, "parameters": m["params"], "prompt": f"{pt.name}@v{pt.version}", "json_mode": pt.response_format == "json_files"})
                db.add(t)
                db.flush()
                ids.append(t.id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise
    return run, ids


# ---- trial pipeline (eval worker) ---------------------------------------------------------------------------------
def compute_cost(provider: str, model: str, usage: dict | None, simulated: bool) -> float | None:
    if not usage:
        return None
    if simulated:
        return 0.0
    try:
        price = json.loads(get_settings().llm_pricing_json).get(f"{provider}/{model}")
    except ValueError:
        price = None
    if not price:
        return None
    return round(usage["input_tokens"] / 1e6 * price["input_per_mtok"] + usage["output_tokens"] / 1e6 * price["output_per_mtok"], 8)


def _claim(db: Session, trial_id: uuid.UUID) -> bool:
    now = utcnow()
    stale = now - timedelta(seconds=get_settings().eval_stale_trial_seconds)
    res = db.execute(update(EvalTrial).where(EvalTrial.id == trial_id, or_(EvalTrial.status == "queued", and_(EvalTrial.status == "calling", EvalTrial.started_at < stale)))
                     .values(status="calling", started_at=now, attempts=EvalTrial.attempts + 1, worker=WORKER))
    db.commit()
    return res.rowcount == 1


def run_trial(trial_id: uuid.UUID, limiter, sleep: Callable[[float], None] | None = None, session_factory: Callable[[], Session] | None = None,
              enqueue_exec: Callable[[list[uuid.UUID]], int] | None = None, enqueue_judge: Callable[[uuid.UUID], None] | None = None) -> str:
    """Returns skipped | cancelled | executing | completed | failed. Raises Deferred when the provider concurrency limit is reached."""
    import time as _t
    from app.execution import dispatch as exec_dispatch
    enqueue_exec = enqueue_exec or exec_dispatch.enqueue_jobs
    with (session_factory or SessionLocal)() as db:
        tr = db.get(EvalTrial, trial_id)
        if tr is None or tr.status in TERMINAL or tr.status == "executing":
            return "skipped"
        run = db.get(EvaluationRun, tr.run_id)
        if run.status in ("cancelled", "failed", "completed"):
            db.execute(update(EvalTrial).where(EvalTrial.id == trial_id, EvalTrial.status == "queued").values(status="cancelled", finished_at=utcnow()))
            db.commit()
            return "cancelled"
        lease = uuid.uuid4().hex
        if not limiter.acquire(tr.provider, lease):
            raise Deferred()
        try:
            if not _claim(db, trial_id):
                return "skipped"
            db.execute(update(EvaluationRun).where(EvaluationRun.id == run.id, EvaluationRun.status == "queued").values(status="running", started_at=utcnow(), attempts=EvaluationRun.attempts + 1))
            db.commit()
            tr = db.get(EvalTrial, trial_id)
            cfg = run.config["eval"]
            req = LLMRequest(model=tr.model, messages=[Message(m["role"], m["content"]) for m in tr.request["messages"]], temperature=tr.params.get("temperature"),
                             max_tokens=tr.params.get("max_tokens", 2048), top_p=tr.params.get("top_p"), seed=tr.params.get("seed"), json_mode=tr.request.get("json_mode", False),
                             timeout_s=float(cfg["timeout_s"]), trial_key=f"{tr.task_slug}:{tr.model_key}:{tr.trial_index}", metadata={"trial_index": tr.trial_index})
            provider = registry.build(tr.provider)
            try:
                resp, events = call_with_retry(provider, req, cfg["max_retries"], get_settings().llm_max_retry_wait_s, sleep or _t.sleep)
            except ProviderError as e:
                return _finish_provider_error(db, tr, e)
        finally:
            limiter.release(tr.provider, lease)
        return _after_response(db, tr, run, resp, events, enqueue_exec, enqueue_judge)


def _finish_provider_error(db: Session, tr: EvalTrial, e: ProviderError) -> str:
    c = cls.classify(provider_error={"kind": e.kind, "attempts": getattr(e, "attempts", 1), "message": e.message}, parse=None, execution=None, oracle=None)
    db.execute(update(EvalTrial).where(EvalTrial.id == tr.id).values(
        status="failed", finished_at=utcnow(), error=redact(str(e))[:1000], classification=c, response_meta={"retry_events": redact_obj(getattr(e, "events", []))}, score={}, final_score=None))
    db.commit()
    _progress(db, tr.run_id)
    finalize_eval_if_done(db, tr.run_id)
    return "failed"


def _after_response(db: Session, tr: EvalTrial, run: EvaluationRun, resp, events, enqueue_exec, enqueue_judge) -> str:
    s = get_settings()
    text = redact((resp.text or "")[: s.llm_max_response_chars])
    usage = {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens, "total": resp.usage.total} if resp.usage else None
    fmt = run.config["prompt"]["format"]
    filename = run.config["tasks_info"][tr.task_slug]["filename"]
    pr = extract.parse_response(text, fmt, filename)
    meta = {"finish_reason": resp.finish_reason, "request_id": resp.request_id, "attempts": resp.attempts, "retry_events": redact_obj(events), "simulated": resp.simulated}
    vals = dict(response_text=text, response_meta=meta, usage=usage, latency_ms=resp.latency_ms, parse=pr.as_dict(), extracted_code=pr.code if pr.ok else None,
                cost_usd=compute_cost(tr.provider, tr.model, usage, resp.simulated))
    if not pr.ok:
        db.execute(update(EvalTrial).where(EvalTrial.id == tr.id).values(**vals))
        db.commit()
        tr = db.get(EvalTrial, tr.id)
        _finish_trial(db, tr, run, None, enqueue_judge)
        return "completed"
    job = ExecutionResult(run_id=run.id, task_id=tr.task_id, task_slug=tr.task_slug, phase="model", control_id=str(tr.id), repeat_index=0, status="queued",
                          image=run.config["plans"][tr.task_slug]["image"])
    db.add(job)
    db.flush()
    db.execute(update(EvalTrial).where(EvalTrial.id == tr.id).values(**vals, status="executing", exec_job_id=job.id))
    db.commit()
    enqueue_exec([job.id])
    return "executing"


# ---- scoring (called when the sandbox job finishes; runs in the exec worker, no network) ----------------------------
def on_exec_done(db: Session, job_id: uuid.UUID, enqueue_judge: Callable[[uuid.UUID], None] | None = None) -> None:
    job = db.get(ExecutionResult, job_id)
    tr = db.scalar(select(EvalTrial).where(EvalTrial.exec_job_id == job_id))
    if tr is None or tr.status in TERMINAL:
        return
    run = db.get(EvaluationRun, tr.run_id)
    _finish_trial(db, tr, run, job, enqueue_judge)


def _oracle_status(db: Session, run: EvaluationRun, slug: str) -> dict | None:
    rt = db.scalar(select(EvaluationRun).where(EvaluationRun.version_id == run.version_id, EvaluationRun.kind == "oracle", EvaluationRun.status == "completed")
                   .order_by(EvaluationRun.created_at.desc()).limit(1))
    if rt is None:
        return None
    t = (rt.summary or {}).get("tasks", {}).get(slug)
    if not t:
        return None
    from app.models import Finding
    rules = [f.rule_id for f in db.scalars(select(Finding).where(Finding.run_id == rt.id, Finding.task_slug == slug))]
    return {"verdict": t["verdict"], "rules": rules, "run_id": str(rt.id)}


def _finish_trial(db: Session, tr: EvalTrial, run: EvaluationRun, job: ExecutionResult | None, enqueue_judge) -> None:
    cfg = run.config["eval"]
    info = run.config["tasks_info"][tr.task_slug]
    executed = job is not None and job.outcome not in (None, "config_error", "cancelled")
    tests = (job.tests if job else []) or []
    ex = {"outcome": job.outcome, "tests": tests, "summary": job.summary, "error": job.error, "duration_ms": job.duration_ms, "exit_code": job.exit_code,
          "peak_memory_mb": job.peak_memory_mb, "job_id": str(job.id)} if job else None
    sc = scoring.score_assertions(cfg["assertions"], parse_ok=bool(tr.parse.get("ok")), response_text=tr.response_text or "", code=tr.extracted_code, tests=tests, executed=executed)
    sc["rubric"] = scoring.score_rubric(info["rubric"], tests, executed) if info["rubric"] else None
    sc["execution"] = ex
    ident = bool(tr.extracted_code) and hashlib.sha256(_norm_code(tr.extracted_code).encode()).hexdigest() == info.get("ref_hash")
    c = cls.classify(provider_error=None, parse=tr.parse, execution=ex, oracle=_oracle_status(db, run, tr.task_slug), identical_to_reference=ident)
    want_judge = bool(cfg.get("judge")) and bool(tr.parse.get("ok")) and bool(info["rubric"])
    inf_fail = c["category"] in ("infrastructure_error",)
    db.execute(update(EvalTrial).where(EvalTrial.id == tr.id, EvalTrial.status.in_(["calling", "executing"])).values(
        status="failed" if inf_fail else "completed", finished_at=utcnow(), score=sc, final_score=None if inf_fail else sc["score"], classification=c,
        judge={"status": "pending", "subjective": True} if want_judge else None, error=(job.error if job and inf_fail else None)))
    db.commit()
    _progress(db, tr.run_id)
    if want_judge:
        (enqueue_judge or _default_enqueue_judge)(tr.id)
    finalize_eval_if_done(db, tr.run_id)


def _default_enqueue_judge(trial_id: uuid.UUID) -> None:
    try:
        from app.worker import celery_app
        celery_app.send_task("evalforge.eval.judge", args=[str(trial_id)], queue="eval")
    except Exception:  # noqa: BLE001
        log.exception("could not enqueue judge for %s", trial_id)


def _progress(db: Session, run_id: uuid.UUID) -> None:
    n = db.scalar(select(func.count()).select_from(EvalTrial).where(EvalTrial.run_id == run_id, EvalTrial.status.in_(TERMINAL)))
    db.execute(update(EvaluationRun).where(EvaluationRun.id == run_id).values(progress_done=n))
    db.commit()


def run_judge(trial_id: uuid.UUID, limiter, sleep=None, session_factory=None) -> str:
    import time as _t
    with (session_factory or SessionLocal)() as db:
        tr = db.get(EvalTrial, trial_id)
        if tr is None or not tr.judge or tr.judge.get("status") != "pending":
            return "skipped"
        run = db.get(EvaluationRun, tr.run_id)
        jc = run.config["eval"]["judge"]
        info = run.config["tasks_info"][tr.task_slug]
        crit = [c for c in info["rubric"] if c.get("kind") == "manual"] or info["rubric"]
        lease = uuid.uuid4().hex
        if not limiter.acquire(jc["provider"], lease):
            raise Deferred()
        try:
            req = judge_mod.build_request(jc["model"], tr.task_slug, info["instructions"], crit, tr.response_text or "", float(run.config["eval"]["timeout_s"]), f"{tr.id}")
            try:
                resp, _ = call_with_retry(registry.build(jc["provider"]), req, run.config["eval"]["max_retries"], get_settings().llm_max_retry_wait_s, sleep or _t.sleep)
                j = judge_mod.parse_judgment(resp.text, crit)
                j.update(provider=jc["provider"], model=jc["model"], simulated=resp.simulated)
            except ProviderError as e:
                j = {"status": "failed", "error": e.message}
        finally:
            limiter.release(jc["provider"], lease)
        j.update(subjective=True, note="LLM judgment: subjective and advisory. Not part of the deterministic score.")
        if jc["provider"] == "mock":
            j["note"] += " Produced by the MOCK provider (simulated)."
        db.execute(update(EvalTrial).where(EvalTrial.id == trial_id).values(judge=redact_obj(j)))
        db.commit()
        finalize_eval_if_done(db, tr.run_id)
        return j["status"]


# ---- finalize / management ----------------------------------------------------------------------------------------
def trial_dict(t: EvalTrial) -> dict:
    return {"id": str(t.id), "model_key": t.model_key, "provider": t.provider, "model": t.model, "is_mock": t.is_mock, "task_slug": t.task_slug, "trial_index": t.trial_index,
            "status": t.status, "final_score": t.final_score, "classification": t.classification, "latency_ms": t.latency_ms, "usage": t.usage, "cost_usd": t.cost_usd,
            "judge": t.judge, "score": t.score}


def run_aggregate(db: Session, run_id: uuid.UUID) -> dict:
    ts = db.scalars(select(EvalTrial).where(EvalTrial.run_id == run_id)).all()
    return agg.aggregate([trial_dict(t) for t in ts])


def finalize_eval_if_done(db: Session, run_id: uuid.UUID) -> bool:
    open_n = db.scalar(select(func.count()).select_from(EvalTrial).where(EvalTrial.run_id == run_id, EvalTrial.status.in_(["queued", "calling", "executing"])))
    if open_n:
        return False
    pending = db.scalars(select(EvalTrial.judge).where(EvalTrial.run_id == run_id, EvalTrial.judge.is_not(None))).all()
    if any(j.get("status") == "pending" for j in pending if isinstance(j, dict)):
        return False
    won = db.execute(update(EvaluationRun).where(EvaluationRun.id == run_id, EvaluationRun.status.in_(["queued", "running"])).values(status="completed", finished_at=utcnow())).rowcount == 1
    if not won:
        db.rollback()
        return False
    run = db.get(EvaluationRun, run_id)
    a = run_aggregate(db, run_id)
    n_cancel = db.scalar(select(func.count()).select_from(EvalTrial).where(EvalTrial.run_id == run_id, EvalTrial.status == "cancelled")) or 0
    if n_cancel:
        run.status = "cancelled"
    run.summary = {"aggregate": a, "trials": run.progress_total, "cancelled_trials": n_cancel, "contains_mock_results": a["contains_mock_results"]}
    run.progress_done = run.progress_total
    db.commit()
    return True


def pending_trial_ids(db: Session, run_id: uuid.UUID) -> list[uuid.UUID]:
    stale = utcnow() - timedelta(seconds=get_settings().eval_stale_trial_seconds)
    db.execute(update(EvalTrial).where(EvalTrial.run_id == run_id, EvalTrial.status == "calling", EvalTrial.started_at < stale).values(status="queued"))
    db.commit()
    return list(db.scalars(select(EvalTrial.id).where(EvalTrial.run_id == run_id, EvalTrial.status == "queued")))


def cancel_run(db: Session, run: EvaluationRun) -> None:
    if run.status not in ("queued", "running"):
        raise ValueError(f"cannot cancel a run in state '{run.status}'")
    db.execute(update(EvalTrial).where(EvalTrial.run_id == run.id, EvalTrial.status.in_(["queued"])).values(status="cancelled", finished_at=utcnow()))
    db.execute(update(ExecutionResult).where(ExecutionResult.run_id == run.id, ExecutionResult.status == "queued").values(status="cancelled", outcome="cancelled", finished_at=utcnow()))
    db.execute(update(EvalTrial).where(EvalTrial.run_id == run.id, EvalTrial.status == "executing", EvalTrial.exec_job_id.in_(
        select(ExecutionResult.id).where(ExecutionResult.run_id == run.id, ExecutionResult.status == "cancelled"))).values(status="cancelled", finished_at=utcnow()))
    db.commit()
    if not finalize_eval_if_done(db, run.id):
        db.execute(update(EvaluationRun).where(EvaluationRun.id == run.id, EvaluationRun.status.in_(["queued", "running"])).values(status="cancelled", finished_at=utcnow()))
        db.commit()


def fail_trial_permanently(trial_id: uuid.UUID, error: str, session_factory=None) -> None:
    with (session_factory or SessionLocal)() as db:
        c = cls._c("infrastructure_error", 0.8, "The evaluation worker failed unexpectedly while processing this trial.", [{"type": "error", "message": redact(error)[:300]}])
        db.execute(update(EvalTrial).where(EvalTrial.id == trial_id, EvalTrial.status.in_(["queued", "calling"])).values(status="failed", finished_at=utcnow(), error=redact(error)[:1000], classification=c))
        db.commit()
        tr = db.get(EvalTrial, trial_id)
        _progress(db, tr.run_id)
        finalize_eval_if_done(db, tr.run_id)
