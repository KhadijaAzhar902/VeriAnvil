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
| evaluation_runs | kind (qc/oracle/model_eval/regression), status, model, timings, summary |
| findings | category, severity, code, message, evidence; the basis of the QC verdict |
| execution_results | per-task exit code, pass/fail, timeout, duration, memory, output tails |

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
