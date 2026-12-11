# Architecture

## Shape
A modular monolith: one FastAPI service, one Celery worker image (same codebase), PostgreSQL, Redis, a Next.js UI. No microservices until a boundary demands one.

```
Browser -? Next.js :3000 -? FastAPI :8000 -? PostgreSQL
                               ¦  +-? /metrics ?- Prometheus
                               +-? Redis ?- Celery worker -? (Phase 3) sandbox runner
```

## Backend layout (`backend/app`)
- `core/` settings (env-driven), DB engine/session.
- `models/` SQLAlchemy models: `Benchmark ? Task ? Rubric`, `EvaluationRun ? Finding, ExecutionResult`.
- `schemas.py` Pydantic I/O models; `api/routes.py` health + `/api/v1` endpoints.
- `worker.py` Celery app (only a `ping` probe in Phase 1).
- `migrations/` Alembic (`0001` creates the full Phase 1 schema).

Planned modules: `qc/` (rule-based checks emitting `Finding`s), `sandbox/` (runner), `providers/` (LLM adapter interface), `reporting/` (GO / NO-GO / REVIEW from findings).

## Data model
| Table | Purpose |
|---|---|
| benchmarks | package metadata, source (`synthetic`/`open_source`/`upload`), config, verdict |
| tasks | instructions, reference solution + test suite paths, environment limits |
| rubrics | per-task weighted criteria (JSON) |
| evaluation_runs | kind, status (queued/running/completed/failed), verdict, ruleset version, attempts, error, progress, summary; partial unique index = one active/completed QC run per (version, ruleset) |
| findings | rule_id, category, severity, confidence, message, file, task, evidence, remediation, fingerprint; unique per (run, fingerprint) |
| execution_results | per-task exit code, pass/fail, timeout, duration, memory, output tails |

## QC run lifecycle
POST /packages (or POST /runs) -> create_qc_run (idempotent, DB-enforced) -> Celery evalforge.qc.run.
- **States:** queued -> running -> completed | failed. Progress (progress_done/total) is persisted per rule batch.
- **Idempotency:** the worker claims a run with an atomic UPDATE ... WHERE status='queued' (or a *stale* unning run older than QC_STALE_RUN_SECONDS, which recovers from a crashed worker). Duplicate deliveries return skipped. Findings are replaced transactionally, so re-execution never duplicates.
- **Retries:** only transient infrastructure errors (DB/storage) retry, with exponential backoff, at most QC_MAX_RETRIES times; the run is released back to queued between attempts and marked ailed (with the error) when exhausted. Permanent errors (missing archive, bugs) fail immediately and are visible in the UI, where **Retry** re-queues the same run row.
- **Broker down:** the API still records the run as queued; POST /runs/{id}/requeue re-dispatches.
- **Rule isolation:** a crashing rule is contained, reported as EF-ENG-001, and caps the verdict at REVIEW.
- Celery uses cks_late, eject_on_worker_lost, prefetch 1 and hard/soft time limits.

## Sandbox design (not yet implemented)
Benchmark packages and every line of their code are untrusted. The Phase 3 runner must:
- run each task in a fresh container created by the worker via a Docker API client that is **never** exposed to the container; no Docker socket, no host mounts except a read-only task bundle and a write-only output dir;
- `--network none` by default (per-task allow-list only for dependency install steps, in a separate build stage);
- CPU, memory, PID, disk and wall-clock limits; non-root user; read-only root fs; `cap-drop ALL`; `no-new-privileges`; seccomp default profile;
- no environment variables from the host; no provider keys inside task containers (model calls happen in the worker, not the sandbox);
- archive extraction with path-traversal, symlink and size/zip-bomb checks before anything is written to disk.

Phase 1 ships none of this execution path: `POST /api/v1/runs` only records a `queued` run.

## Conventions
- Metrics shown in the UI must come from `/api/v1/stats/*`; no placeholder numbers.
- Secrets only via environment; `.env` is git-ignored, `.env.example` is the template.
- Provider-independent AI: a future `providers/base.py` interface; no paid API required to run or test.

## Phase 3 additions

* `exec-worker` (Celery queue `exec`) is the only service with Docker API access, via `docker-proxy` on an internal network.
* `app/execution/`: `trust` (allowlist), `runtimes` (image mapping), `workspace` (payload + revalidation), `sandbox` (Docker runner),
  `governor` (Redis resource leases), `service` (lifecycle), `analysis`/`outcomes` (pure verdict logic), `janitor`, `tasks`.
* `runtime/py312/`: the trusted image (entrypoint + pytest plugin). Data: `execution_results` is the job table; runtime runs are
  `evaluation_runs` with `kind='oracle'`; findings use `EF-RUN-*`. Details: [EXECUTION.md](EXECUTION.md).

## Phase 4 additions

- `app/llm/` provider abstraction (httpx; mock; retry/rate-limit handling; redaction), `app/evaluation/` (prompts, extraction, scoring, classification, aggregation, judge, service, Celery tasks), `app/api/evaluation.py`.
- Services: `eval-worker` calls providers over the network with **no Docker access**; `exec-worker` remains the only sandbox executor. Queues: `celery` (QC), `exec`, `eval`.
- Tables (migration 0004): `prompt_templates`, `eval_configs` (immutable versions), `eval_trials`. Runs reuse `evaluation_runs` with `kind=model_eval`.
- Flow: API creates run + trials -> eval worker claims a trial (atomic UPDATE), calls the provider under a Redis per-provider limiter -> parse -> sandbox job (`ExecutionResult`, phase `model`) on the exec queue -> completion hook scores, classifies, optionally judges -> conditional-UPDATE finalizer.

## Phase 5 additions

- `app/intel/`: `versions.py` (fingerprint diff), `regression.py` (pure comparison over normalised datasets), `gates.py` (policies and decisions), `analytics.py`, `reports.py` (CSV/HTML); API in `app/api/intel.py`; migration 0005.
- Datasets are built either from a run or from an immutable `eval_baselines.snapshot`; comparison code never touches the database.
- `cli/evalforge_cli.py` is a stdlib-only client of `POST /quality/check`.
