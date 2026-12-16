# Architecture

VeriAnvil is a modular monolith: one FastAPI codebase, Celery workers that run it in three roles, PostgreSQL, Redis and a Next.js UI, all started with Docker Compose.

```mermaid
flowchart LR
  B[Browser] --> W[Next.js UI :3000]
  C[CLI verianvil_cli.py] --> A
  W --> A[FastAPI :8000]
  A --> DB[(PostgreSQL)]
  A --> R[(Redis)]
  R --> QC[QC worker]
  R --> EX[Exec worker]
  R --> EV[Eval worker]
  QC --> DB
  EX --> DB
  EV --> DB
  EX --> DP[docker-proxy<br/>internal network]
  DP --> SB[Sandbox containers<br/>no network]
  EV --> LLM[Mock provider by default]
  EV -. code to run .-> R
  P[Prometheus] --> A
```

## Services
| Service | Role |
|---|---|
| `backend` | API; runs Alembic migrations on start; `/health/ready`, `/metrics`, `/docs` |
| `worker` | static QC (queue `celery`) |
| `exec-worker` | sandboxed validation (queue `exec`); the only service with Docker API access, through `docker-proxy` |
| `eval-worker` | model evaluation (queue `eval`); calls providers; **no** Docker access |
| `frontend` | Next.js UI |
| `postgres`, `redis`, `prometheus` | storage, broker and leases, metrics |

Published ports are bound to `127.0.0.1` only.

## Backend layout (`backend/app`)
| Path | Contents |
|---|---|
| `api/` | routes: core (`routes.py`), execution, evaluation, regression/gates/analytics (`intel.py`) |
| `core/`, `models/`, `schemas.py` | settings, database, SQLAlchemy models, API schemas |
| `ingest/` | archive hardening, manifest validation, immutable versions |
| `qc/` | 53 static rules and the verdict policy ([QC_RULES.md](QC_RULES.md)) |
| `execution/` | allow-list (`trust`), runtime images, workspace, Docker sandbox, resource governor, verdicts, janitor |
| `llm/`, `evaluation/` | provider adapters (mock, optional hosted), prompts, scoring, classification |
| `intel/` | version diff, regression comparison, quality gates, analytics, reports |
| `audit/` | research prototype: verifier stress testing (`python -m app.audit`), separate from the web API ([AUDIT.md](AUDIT.md)) |

Database migrations `0001` to `0005` are in `backend/migrations/versions/`.

## Flow
1. **Ingest.** A ZIP is checked for traversal, symlinks and size limits, then stored as an immutable, checksummed version.
2. **Static QC.** A run is created idempotently and claimed atomically by the worker. Findings carry evidence and a stable fingerprint. Uploaded code is never executed.
3. **Validation.** Only allow-listed synthetic fixtures run: oracle and negative controls in fresh containers with no network, dropped capabilities and CPU, memory, PID, disk and time limits ([EXECUTION.md](EXECUTION.md)).
4. **Evaluation.** Trials call a provider under a per-provider rate limiter; extracted code goes to the sandbox. Billable providers are refused unless explicitly enabled ([EVALUATION.md](EVALUATION.md)).
5. **Regression and gates.** Version diffs by fingerprint, immutable baselines, PASS / FAIL / INCONCLUSIVE decisions ([REGRESSION.md](REGRESSION.md)).

## Public demo
A static export of the same UI reading recorded JSON snapshots, with no backend ([DEMO.md](DEMO.md)).

## Security boundaries
Packages and all code in them are untrusted. Containers are not a sufficient boundary for hostile code, which is why execution is limited to an allow-list. The separate VM setup used for third-party research tasks is described in [product/EXECUTION_SECURITY.md](product/EXECUTION_SECURITY.md).

## Naming
Some identifiers keep the earlier `evalforge` name on purpose ([LEGACY_NAMES.md](LEGACY_NAMES.md)).
