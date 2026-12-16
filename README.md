# VeriAnvil

**Test the tests. Trust the results.**

An open-source research prototype for **AI benchmark integrity**: checking whether benchmark tasks, verifiers and rubrics are sound before anyone trusts the scores. It works alongside evaluation tools such as Harbor and does not replace them.

> **Status: prototype, not production ready.** Read the research findings below before relying on any claim.

**[Live demo](https://khadijaazhar902.github.io/VeriAnvil/)** (synthetic sample data, read-only, no backend) · [Showcase](docs/SHOWCASE.md) · Apache-2.0

## Why
A benchmark score is only as good as the tasks and verifiers behind it. A verifier that is too lenient inflates scores; one that is too strict punishes correct work. VeriAnvil explores how to check that before trusting the numbers.

| Landing page | Dashboard, dark theme |
|---|---|
| ![Demo landing page](docs/screenshots/demo-landing.png) | ![Dashboard in dark theme](docs/screenshots/demo-dashboard-dark.png) |
| ![Evaluation comparison](docs/screenshots/demo-evaluation.png) | ![Execution trace in dark theme](docs/screenshots/demo-execution-dark.png) |

The interface has Light, Dark and System themes and works on desktop and mobile.

## What it does today
- **Ingestion:** secure ZIP upload with a versioned manifest, checksums and immutable benchmark versions ([docs/INGESTION.md](docs/INGESTION.md), [docs/MANIFEST.md](docs/MANIFEST.md)). Uploaded packages are never executed.
- **Static QC:** 53 rules producing evidence-carrying findings (confirmed defects versus heuristic warnings) and a deterministic GO / REVIEW / NO-GO verdict ([docs/QC_RULES.md](docs/QC_RULES.md)).
- **Verifier audit prototype:** perturbs oracle output and checks whether the verifier is too lenient, too strict or flaky, for Harbor-layout tasks ([docs/AUDIT.md](docs/AUDIT.md)).
- **Sandboxed execution** of allow-listed synthetic fixtures only, **LLM evaluation** with a deterministic mock provider, **regression intelligence** and quality gates ([docs/EXECUTION.md](docs/EXECUTION.md), [docs/EVALUATION.md](docs/EVALUATION.md), [docs/REGRESSION.md](docs/REGRESSION.md)).
- **Web UI and CLI** over a FastAPI backend; metrics for Prometheus.

## Research findings (honest summary)
Three experiments tested whether this could find real defects in public benchmarks.

| Experiment | Result |
|---|---|
| 1. Synthetic Python tasks | Works on author-written fixtures. The numbers overstate real accuracy (same author). [Report](docs/product/EXPERIMENT_1.md) |
| 2. Public benchmark compatibility | Could not run any surveyed public agent benchmark as built. [Report](docs/product/EXPERIMENT_2.md) |
| 3 and 3B. Real Terminal-Bench 4.0 vs 4.1 tasks, in an isolated VM | 3 of 6 task pairs ran end to end; 3 were inconclusive for infrastructure reasons. Generic mutation found **0 real defects** in 12 survivors. Eight targeted probes **reproduced 8 verifier gaps that the maintainers had already fixed** (known-defect reproduction). **0 new defects were discovered.** [3](docs/product/EXPERIMENT_3.md), [3B](docs/product/EXPERIMENT_3B.md), [closure](docs/product/PROJECT_CLOSURE.md) |

What this does **not** show: that the tool finds defects that maintainers have not found. The probes were designed after reading fix history, by one author, on a small sample. No commercial or competitive claim is made. Reusable parts (a sealed-VM executor, a two-verifier judge, the probe families) are listed in the closure document.

## Architecture
```mermaid
flowchart LR
  U[Browser] --> W[Next.js UI :3000]
  W --> A[FastAPI :8000]
  A --> P[(PostgreSQL)]
  A --> R[(Redis)]
  R --> QC[QC worker]
  R --> EX[Exec worker]
  R --> EV[Eval worker]
  QC --> P
  EX --> S[Network-less Docker sandbox\nallow-listed fixtures only]
  EV --> M[Mock / optional LLM provider\nbillable calls off by default]
  A --> PR[Prometheus /metrics]
```
Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Isolation for third-party experiments: [docs/product/EXECUTION_SECURITY.md](docs/product/EXECUTION_SECURITY.md).

## Stack
FastAPI · SQLAlchemy 2 + Alembic · PostgreSQL 16 · Celery + Redis 7 · Next.js 15 (TypeScript, Tailwind 4) · Prometheus · Docker Compose · pytest · GitHub Actions.

## Quick start
```powershell
copy .env.example .env        # then edit the password
docker compose up -d --build  # migrations run automatically in the backend container
docker compose exec backend python -m app.seed   # loads samples/*.zip through the real upload + worker path
```
| Service | URL |
|---|---|
| Web UI | http://localhost:3000 |
| API docs | http://localhost:8000/docs |
| Readiness | http://localhost:8000/health/ready |
| Metrics | http://localhost:8000/metrics |
| Prometheus | http://localhost:9090 |

`samples/` holds original synthetic packages (one valid, several deliberately defective). The hostile archives the API must reject are not committed; `python -m tests.fixtures.build_samples ../samples` writes them to `samples/malicious/` along with the other samples.

Postgres and Redis are published on host ports 5433 / 6380 (127.0.0.1 only). Use `127.0.0.1`, not `localhost`, in host-side URLs: on Windows `localhost` can resolve to IPv6 and hang.

## Backend development (outside Docker)
```powershell
cd backend
py -3.12 -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m uvicorn app.main:app --reload
```

## Tests
```powershell
cd backend
.\.venv\Scripts\python -m pytest                       # unit + SQLite workflow + PostgreSQL integration (needs the compose postgres)
$env:EVALFORGE_REQUIRE_PG=1; pytest tests/integration  # fail instead of skip when PostgreSQL is unreachable
$env:EVALFORGE_E2E_URL="http://127.0.0.1:8000"; pytest tests/e2e   # true end-to-end against the running stack + Celery worker
```
PostgreSQL integration tests create a throwaway database, build it with the real Alembic migrations and drop it afterwards.
Python 3.12 is used because 3.15 is a pre-release.

## Frontend development
`cd frontend; npm ci; npm run dev` (set `NEXT_PUBLIC_API_URL` if the API is not on :8000). Checks: `npx tsc --noEmit`, `npm run lint`, `npm run build`.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Phase 3: sandboxed execution

Oracle + negative-control validation runs in hardened, network-less Docker containers via a dedicated `exec` Celery queue.
Only original synthetic fixtures on an allowlist can execute; uploads are never run. Start the runtime image with
`docker compose --profile build build runtime-py312`, set `OPERATOR_TOKEN` in `.env`, open http://localhost:3000/executions.
Architecture, security limits and the "Docker is not a sufficient boundary for hostile code" caveat: [docs/EXECUTION.md](docs/EXECUTION.md).

## Phase 4: LLM evaluation

Providers: mock (default, deterministic, labelled `MOCK` everywhere), Ollama, OpenAI-compatible, OpenAI, Anthropic, Gemini.
Real hosted providers are **billable and refused** unless `LLM_BILLABLE_ENABLED=true`, a key is set, and the run is explicitly approved.
Keys are server-side only (eval worker); they never appear in logs, API responses or reports.
Model-written code runs only in the Phase 3 sandbox, only for allow-listed benchmarks.
UI: `/evaluations` (configure, history, live progress) and `/evaluations/<id>` (comparison, failure distribution, trace explorer, side-by-side, report download).
Details: [docs/EVALUATION.md](docs/EVALUATION.md). New service: `eval-worker` (queue `eval`, no Docker access). Migration `0004` is additive.

## Phase 5: regression intelligence

Version diff by stable finding fingerprints, immutable evaluation baselines, regression detection with explicit handling of incomparable / missing / insufficient data, quality gates (PASS / FAIL / INCONCLUSIVE), the `evalforge check` CLI for CI, analytics with JSON / CSV / HTML reports.
UI: `/regression`, `/regression/versions`, `/gates`, `/analytics`. Details and CLI exit codes: [docs/REGRESSION.md](docs/REGRESSION.md); changes: [CHANGELOG.md](CHANGELOG.md).
Security: generated code runs in the sandbox only for predefined mock outputs (`MODEL_CODE_EXEC_PROVIDERS=mock`). CORS origins are configured with `CORS_ORIGINS` (default: `localhost` and `127.0.0.1` on port 3000).

## Licence
[Apache-2.0](LICENSE), with third-party attribution in [NOTICE](NOTICE). The synthetic samples are original. Third-party material is limited to short Terminal-Bench excerpts in `experiments/diff3/`. This project is not affiliated with Harbor or Terminal-Bench.

## Contributing and security
[CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) · [CHANGELOG.md](CHANGELOG.md)
