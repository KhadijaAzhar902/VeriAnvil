"""Runtime-validation lifecycle: create (idempotent), claim, execute, persist, retry, finalize. Used by API + Celery tasks."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import socket
import uuid
from datetime import timedelta
from typing import Callable

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError, InterfaceError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.execution import analysis, outcomes as oc, runtimes, trust, workspace
from app.execution.governor import Governor, new_lease_id
from app.execution.rules import RUNTIME_RULES
from app.execution.spec import JobSpec, Runner, SandboxResult
from app.ingest.manifest import effective_environment, parse_manifest_lenient
from app.ingest.package import PackageView
from app.ingest.service import storage_path
from app.models import (
    Benchmark, BenchmarkVersion, EvaluationRun, ExecutionResult, Finding, RunKind, RunStatus, Task, utcnow,
)

log = logging.getLogger(__name__)
WORKER = f"{socket.gethostname()}:{os.getpid()}"
TERMINAL = ("completed", "failed", "cancelled")
MAX_TESTS_STORED = 500


class ExecutionBlocked(Exception):
    pass


class TransientExecError(Exception):
    """Infrastructure hiccup: the Celery task retries with bounded backoff."""


class Deferred(Exception):
    """No capacity right now. Not an error and not counted as a retry."""


# --- planning -------------------------------------------------------------------------------------------------------
def build_plans(path, repeats: int) -> tuple[dict, list[dict]]:
    """Reads the manifest and returns ({slug: plan-dict}, config-level problems). No code is executed."""
    s = get_settings()
    plans: dict[str, dict] = {}
    with PackageView(path) as pkg:
        raw = json.loads(pkg.read("manifest.json") or b"null")
        lm = parse_manifest_lenient(raw)
        for _, _, spec in lm.tasks:
            if spec is None:
                continue
            env = effective_environment(spec, lm.defaults)
            problems: list[str] = []
            prof = runtimes.resolve_image(env.get("image"))
            if prof is None:
                problems.append(f"image '{env.get('image')}' is not a supported trusted runtime (images from packages are never pulled or built)")
            if (p := runtimes.check_dependencies(prof or runtimes.profiles()[0], spec.dependencies.python)):
                problems += p
            if env.get("network", "none") != "none":
                problems.append("network access is not available in the sandbox (network must be 'none')")
            to, mem, cpus = int(env.get("timeout_s", s.exec_default_timeout_s)), int(env.get("memory_mb", s.exec_default_memory_mb)), float(env.get("cpus", s.exec_default_cpus))
            if spec.verifier and spec.verifier.timeout_s:
                to = min(to, spec.verifier.timeout_s) if "timeout_s" in env else spec.verifier.timeout_s
            if to > s.exec_max_timeout_s or mem > s.exec_max_memory_mb or cpus > s.exec_max_cpus:
                problems.append(f"requested limits (timeout {to}s, memory {mem}MB, cpus {cpus}) exceed platform maximums "
                                f"({s.exec_max_timeout_s}s, {s.exec_max_memory_mb}MB, {s.exec_max_cpus})")
            if (spec.verifier and spec.verifier.type != "pytest") or not spec.tests:
                problems.append("only pytest verifiers with declared test files are supported")
            if not spec.reference_solution:
                problems.append("task has no reference solution to use as oracle")
            for rel in [*spec.tests, spec.reference_solution or "", *[c.path for c in spec.negative_controls]]:
                if rel and not pkg.has(rel):
                    problems.append(f"declared file missing from archive: {rel}")
            plans[spec.id] = {
                "slug": spec.id, "tests": spec.tests, "solution": spec.reference_solution or "", "timeout_s": to, "memory_mb": mem,
                "cpus": cpus, "network": env.get("network", "none"), "image": prof.image if prof else None, "problems": problems,
                "controls": [{"id": c.id, "path": c.path, "expected_failures": c.expected_failures,
                              "identical_to_oracle": bool(spec.reference_solution) and pkg.read(c.path) is not None and pkg.read(c.path) == pkg.read(spec.reference_solution)}
                             for c in spec.negative_controls],
            }
    return plans, []


def create_runtime_run(db: Session, version: BenchmarkVersion, repeats: int | None = None) -> tuple[EvaluationRun, bool]:
    """Idempotent: one queued/running runtime run per version. Raises ExecutionBlocked for untrusted packages."""
    s = get_settings()
    if (why := trust.block_reason(version.sha256)):
        raise ExecutionBlocked(why)
    active = select(EvaluationRun).where(EvaluationRun.version_id == version.id, EvaluationRun.kind == RunKind.oracle.value,
                                         EvaluationRun.status.in_(["queued", "running"]))
    if (ex := db.scalar(active)):
        return ex, False
    reps = max(1, min(repeats or s.exec_default_repeats, s.exec_max_repeats))
    path = storage_path(version.sha256)
    workspace.verify_archive(path, version.sha256)
    plans, _ = build_plans(path, reps)
    slug_to_task = {t.slug: t.id for t in db.scalars(select(Task).where(Task.version_id == version.id))}
    run = EvaluationRun(benchmark_id=version.benchmark_id, version_id=version.id, kind=RunKind.oracle.value, status=RunStatus.queued.value,
                        config={"repeats": reps, "plans": plans, "runtime_image": s.exec_runtime_image})
    db.add(run)
    db.flush()
    n = 0
    for slug, p in plans.items():
        if p["problems"] or slug not in slug_to_task:
            continue
        subjects = [""] + [c["id"] for c in p["controls"]]
        for cid in subjects:
            for r in range(reps):
                db.add(ExecutionResult(run_id=run.id, task_id=slug_to_task[slug], task_slug=slug, phase="oracle" if not cid else "negative_control",
                                       control_id=cid, repeat_index=r, status="queued", image=p["image"]))
                n += 1
    run.progress_total = n
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return db.scalar(active), False
    if n == 0:
        finalize_if_done(db, run.id)
        db.refresh(run)
    return run, True


def job_ids(db: Session, run_id: uuid.UUID, only_open: bool = True) -> list[uuid.UUID]:
    q = select(ExecutionResult.id).where(ExecutionResult.run_id == run_id)
    if only_open:
        q = q.where(ExecutionResult.status == "queued")
    return list(db.scalars(q.order_by(ExecutionResult.repeat_index, ExecutionResult.control_id)))


# --- claim / execute ------------------------------------------------------------------------------------------------
def _claim(db: Session, job_id: uuid.UUID) -> bool:
    now = utcnow()
    stale = now - timedelta(seconds=get_settings().exec_stale_job_seconds)
    res = db.execute(update(ExecutionResult).where(
        ExecutionResult.id == job_id,
        or_(ExecutionResult.status == "queued", and_(ExecutionResult.status == "running", ExecutionResult.started_at < stale)),
    ).values(status="running", started_at=now, finished_at=None, attempts=ExecutionResult.attempts + 1, worker=WORKER))
    db.commit()
    return res.rowcount == 1


def _set_run_running(db: Session, run_id: uuid.UUID) -> None:
    db.execute(update(EvaluationRun).where(EvaluationRun.id == run_id, EvaluationRun.status == "queued")
               .values(status="running", started_at=utcnow(), attempts=EvaluationRun.attempts + 1))
    db.commit()


def execute_job(job_id: uuid.UUID, runner: Runner, governor: Governor, retries_so_far: int = 0,
                session_factory: Callable[[], Session] | None = None) -> str:
    """Returns completed | skipped | cancelled | failed. Raises Deferred (no capacity) or TransientExecError (retry)."""
    s = get_settings()
    with (session_factory or SessionLocal)() as db:
        job = db.get(ExecutionResult, job_id)
        if job is None or job.status in TERMINAL:
            return "skipped"
        run = db.get(EvaluationRun, job.run_id)
        if run.status in ("cancelled", "failed", "completed"):
            if job.status == "queued":
                db.execute(update(ExecutionResult).where(ExecutionResult.id == job_id, ExecutionResult.status == "queued").values(status="cancelled", outcome=oc.CANCELLED, finished_at=utcnow()))
                db.commit()
            return "cancelled"
        plan = run.config["plans"][job.task_slug]
        version = db.get(BenchmarkVersion, run.version_id)
        lease = new_lease_id()
        if not governor.acquire(lease, int(plan["cpus"] * 1000), plan["memory_mb"]):
            raise Deferred()
        try:
            if not _claim(db, job_id):
                return "skipped"
            _set_run_running(db, run.id)
            override = None
            s_ = get_settings()
            if job.phase == "model":  # model-evaluation candidate: untrusted code, executed only here, inside the sandbox
                from app.models import EvalTrial
                tr = db.get(EvalTrial, uuid.UUID(job.control_id))
                if tr is None or tr.provider not in s_.model_code_exec_provider_list:  # defence in depth (also checked at run creation)
                    return _persist(db, job_id, SandboxResult(), oc.CONFIG_ERROR, "generated-code execution is not permitted for this provider", plan, retries_so_far)
                override = (tr.extracted_code or "").encode()
            res, outcome, err = _run_one(version, plan, job, runner, run, override)
        finally:
            governor.release(lease)
        return _persist(db, job_id, res, outcome, err, plan, retries_so_far)


def _run_one(version, plan, job, runner, run, override: bytes | None = None) -> tuple[SandboxResult, str, str | None]:
    s = get_settings()
    if (why := trust.block_reason(version.sha256)):  # re-checked at execution time
        return SandboxResult(), oc.CONFIG_ERROR, why
    try:
        path = storage_path(version.sha256)
        workspace.verify_archive(path, version.sha256)
        tp = workspace.TaskPlan(plan["slug"], plan["tests"], plan["solution"], plan["controls"], plan["timeout_s"], plan["memory_mb"], plan["cpus"], plan["network"])
        ctrl = next((c["path"] for c in plan["controls"] if c["id"] == job.control_id), None) if job.control_id else None
        payload = workspace.build_payload(path, tp, ctrl, job.repeat_index, s.exec_max_log_bytes, override)
    except workspace.IntegrityError as e:
        return SandboxResult(), oc.CONFIG_ERROR, f"integrity: {e}"
    except FileNotFoundError as e:
        return SandboxResult(), oc.CONFIG_ERROR, f"integrity: {e}"
    spec = JobSpec(str(job.id), plan["image"], plan["timeout_s"], plan["memory_mb"], plan["cpus"], s.exec_pids_limit, s.exec_disk_mb, s.exec_max_log_bytes, payload)
    res = runner.run(spec)
    return res, oc.classify(res, plan["memory_mb"]), res.infra_error


def _persist(db: Session, job_id: uuid.UUID, res: SandboxResult, outcome: str, err: str | None, plan: dict, retries: int) -> str:
    s = get_settings()
    if outcome == oc.INFRA_ERROR:
        job = db.get(ExecutionResult, job_id)
        if job.attempts < s.exec_job_max_retries:
            db.execute(update(ExecutionResult).where(ExecutionResult.id == job_id, ExecutionResult.status == "running")
                       .values(status="queued", error=(err or "")[:1000]))
            db.commit()
            raise TransientExecError(err)
    f = res.frame or {}
    tests = (f.get("tests") or [])[:MAX_TESTS_STORED]
    summary = {
        **oc.summarize(tests), "collected": f.get("collected"), "pytest_exitstatus": f.get("pytest_exitstatus"),
        "collection_errors": (f.get("collection_errors") or [])[:20], "packages": f.get("packages"), "stage": f.get("stage"),
        "stdout_truncated": f.get("stdout_truncated"), "stderr_truncated": f.get("stderr_truncated"),
        "cpu_user_s": f.get("cpu_user_s"), "cpu_sys_s": f.get("cpu_sys_s"), "harness_ms": f.get("harness_ms"),
        "missing_module": oc.missing_module(res.frame), "wall_timed_out": res.wall_timed_out, "setup_error": f.get("setup_error"),
    }
    peak = f.get("peak_rss_kb")
    sandbox = {"hardening": res.effective_host_config, "limits": {k: plan[k] for k in ("timeout_s", "memory_mb", "cpus")},
               "peak_rss_mb": round(peak / 1024, 1) if peak else None, "peak_rss_source": "getrusage(RUSAGE_CHILDREN) inside the container"}
    exit_code = f.get("exit_code") if f else res.exit_code
    status = "failed" if outcome in (oc.INFRA_ERROR, oc.HARNESS_ERROR, oc.CONFIG_ERROR) else "completed"
    db.execute(update(ExecutionResult).where(ExecutionResult.id == job_id, ExecutionResult.status == "running").values(
        status=status, outcome=outcome, finished_at=utcnow(), exit_code=exit_code, passed=(outcome == oc.PASSED),
        timed_out=(outcome == oc.TIMEOUT), duration_ms=f.get("duration_ms") or res.duration_ms, peak_memory_mb=sandbox["peak_rss_mb"],
        oom_killed=res.oom_killed, tests=tests, summary=summary, result_digest=oc.digest(outcome, tests),
        stdout_tail=(f.get("stdout") or "")[-s.exec_max_log_bytes:], stderr_tail=((f.get("stderr") if f else res.raw_log_tail) or "")[-s.exec_max_log_bytes:],
        image_id=res.image_id, container_id=res.container_id, error=(err or "")[:2000] or None, sandbox=sandbox))
    db.commit()
    _after_job(db, job_id)
    return "completed" if status == "completed" else "failed"


def _after_job(db: Session, job_id: uuid.UUID) -> None:
    job = db.get(ExecutionResult, job_id)
    run = db.get(EvaluationRun, job.run_id)
    if run.kind == RunKind.model_eval.value:  # model evaluation: score the candidate; the evaluation service finalizes its own run
        from app.evaluation import service as ev
        ev.on_exec_done(db, job_id)
        return
    _progress(db, job.run_id)
    finalize_if_done(db, job.run_id)


def _progress(db: Session, run_id: uuid.UUID) -> None:
    n = db.scalar(select(func.count()).select_from(ExecutionResult).where(ExecutionResult.run_id == run_id, ExecutionResult.status.in_(TERMINAL)))
    db.execute(update(EvaluationRun).where(EvaluationRun.id == run_id).values(progress_done=n))
    db.commit()


# --- finalize -------------------------------------------------------------------------------------------------------
def finalize_if_done(db: Session, run_id: uuid.UUID) -> bool:
    """Exactly one concurrent caller wins the conditional UPDATE and writes findings + verdict."""
    open_n = db.scalar(select(func.count()).select_from(ExecutionResult).where(ExecutionResult.run_id == run_id, ExecutionResult.status.in_(["queued", "running"])))
    if open_n:
        return False
    won = db.execute(update(EvaluationRun).where(EvaluationRun.id == run_id, EvaluationRun.status.in_(["queued", "running"]))
                     .values(status="completed", finished_at=utcnow())).rowcount == 1
    if not won:
        db.rollback()
        return False
    run = db.get(EvaluationRun, run_id)
    jobs = list(db.scalars(select(ExecutionResult).where(ExecutionResult.run_id == run_id)))
    if any(j.outcome == oc.CANCELLED for j in jobs):
        run.status, run.verdict = "cancelled", None
        db.commit()
        return True
    plans = run.config.get("plans", {})
    by_task: dict[str, list[analysis.Job]] = {}
    for j in jobs:
        ctl = next((c for c in plans.get(j.task_slug, {}).get("controls", []) if c["id"] == j.control_id), {})
        by_task.setdefault(j.task_slug, []).append(analysis.Job(j.task_slug, j.control_id, j.repeat_index, j.outcome or oc.INFRA_ERROR, j.result_digest,
                                                                 j.tests or [], j.error, (j.summary or {}).get("missing_module"),
                                                                 ctl.get("expected_failures", []), bool(ctl.get("identical_to_oracle"))))
    verdicts, details, findings = {}, {}, []
    slug_to_task = {t.slug: t.id for t in db.scalars(select(Task).where(Task.version_id == run.version_id))}
    for slug, p in plans.items():
        if p["problems"]:
            verdicts[slug] = analysis.INCONCLUSIVE
            findings.append(analysis.Finding("EF-RUN-011", slug, "; ".join(p["problems"]), {"problems": p["problems"]}))
            details[slug] = {"preflight_problems": p["problems"]}
            continue
        v, f, d = analysis.analyze_task(slug, by_task.get(slug, []))
        verdicts[slug], details[slug] = v, d
        findings += f
    verdict = analysis.run_verdict(verdicts)
    for f in findings:
        m = RUNTIME_RULES[f.rule_id]
        fp = hashlib.sha256(f"{f.rule_id}|{f.task}|{f.control}".encode()).hexdigest()
        db.add(Finding(run_id=run_id, task_id=slug_to_task.get(f.task), task_slug=f.task, rule_id=f.rule_id, category=m.category, severity=m.severity,
                       confidence="confirmed", title=m.title + (f" ({f.control})" if f.control else ""), message=f.message, evidence={**f.evidence, "control": f.control or None},
                       remediation=m.remediation, fingerprint=fp))
    counts = {}
    for f in findings:
        counts[RUNTIME_RULES[f.rule_id].severity] = counts.get(RUNTIME_RULES[f.rule_id].severity, 0) + 1
    outcomes_count: dict[str, int] = {}
    for j in jobs:
        outcomes_count[j.outcome or "unknown"] = outcomes_count.get(j.outcome or "unknown", 0) + 1
    run.verdict = verdict
    run.summary = {
        "verdict": {"value": verdict, "explanation": analysis.explain(verdict, verdicts), "policy": "runtime-verdict-1",
                    "disclaimer": "Passing tests show consistency between the reference solution and its verifier, not complete correctness."},
        "tasks": {k: {"verdict": v, **details.get(k, {})} for k, v in verdicts.items()}, "counts": counts, "jobs": len(jobs), "job_outcomes": outcomes_count,
    }
    run.progress_done = run.progress_total = len(jobs)
    version = db.get(BenchmarkVersion, run.version_id)
    version.runtime_verdict = verdict
    bm = db.get(Benchmark, version.benchmark_id)
    latest = db.scalar(select(BenchmarkVersion).where(BenchmarkVersion.benchmark_id == bm.id).order_by(BenchmarkVersion.created_at.desc()).limit(1))
    if latest and latest.id == version.id:
        bm.runtime_verdict = verdict
    db.commit()
    return True


# --- management -----------------------------------------------------------------------------------------------------
def requeue_run(db: Session, run: EvaluationRun) -> list[uuid.UUID]:
    """Re-dispatchable jobs: queued ones, plus stale 'running' ones (worker died) and infra-failed ones in an active run."""
    if run.status not in ("queued", "running"):
        raise ValueError(f"cannot requeue a run in state '{run.status}'")
    stale = utcnow() - timedelta(seconds=get_settings().exec_stale_job_seconds)
    db.execute(update(ExecutionResult).where(ExecutionResult.run_id == run.id, ExecutionResult.status == "running", ExecutionResult.started_at < stale).values(status="queued"))
    db.commit()
    return job_ids(db, run.id)


def cancel_run(db: Session, run: EvaluationRun) -> None:
    if run.status not in ("queued", "running"):
        raise ValueError(f"cannot cancel a run in state '{run.status}'")
    db.execute(update(ExecutionResult).where(ExecutionResult.run_id == run.id, ExecutionResult.status == "queued").values(status="cancelled", outcome=oc.CANCELLED, finished_at=utcnow()))
    db.commit()
    finalize_if_done(db, run.id)
    db.refresh(run)
    if run.status != "cancelled":
        db.execute(update(EvaluationRun).where(EvaluationRun.id == run.id, EvaluationRun.status.in_(["queued", "running"])).values(status="cancelled", finished_at=utcnow()))
        db.commit()


def fail_job_permanently(job_id: uuid.UUID, error: str) -> None:
    with SessionLocal() as db:
        db.execute(update(ExecutionResult).where(ExecutionResult.id == job_id, ExecutionResult.status.in_(["queued", "running"])).values(
            status="failed", outcome=oc.INFRA_ERROR, finished_at=utcnow(), error=error[:1000], result_digest=oc.digest(oc.INFRA_ERROR, [])))
        db.commit()
        _after_job(db, job_id)
