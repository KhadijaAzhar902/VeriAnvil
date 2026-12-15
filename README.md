# VeriAnvil

**Test the tests. Trust the results.**

AI benchmark integrity infrastructure: continuous, independent quality assurance for AI benchmarks, datasets and verifiers.
It works alongside evaluation tools such as Harbor and does not replace them.

**Status: prototype.** Not production ready; see the limits below.

The platform underneath is at Phase 5 (regression intelligence, analytics and quality gates).
Static QC (Phase 2) never executes uploaded code. Phase 3 adds Docker-sandboxed oracle / negative-control validation for allow-listed synthetic fixtures only (see docs/EXECUTION.md); Phase 4 evaluates models against those benchmarks (see docs/EVALUATION.md); everything is demonstrable with the deterministic mock provider.

## What works today
- Secure ZIP ingestion with a versioned manifest schema, checksums and immutable benchmark versions ([docs/INGESTION.md](docs/INGESTION.md), [docs/MANIFEST.md](docs/MANIFEST.md)).
- A 53-rule static QC engine producing structured, evidence-carrying findings (confirmed defects vs heuristic warnings) and a deterministic GO / REVIEW / NO-GO verdict ([docs/QC_RULES.md](docs/QC_RULES.md)).
- Asynchronous QC through Celery with idempotent runs, bounded retries and persistent history.
- Web UI: drag-and-drop upload with validation feedback, version history, live run progress, findings explorer, downloadable JSON report, rule catalogue.
- Prototype verifier audit for Harbor-layout Python tasks: is the verifier too lenient, too strict or flaky? ([docs/AUDIT.md](docs/AUDIT.md), [first experiment](docs/product/EXPERIMENT_1.md)). It cannot yet audit any surveyed public agent benchmark ([second experiment](docs/product/EXPERIMENT_2.md)).
- Real-task study on Terminal-Bench 4.0 and 4.1 ([EXPERIMENT_3](docs/product/EXPERIMENT_3.md), [3B](docs/product/EXPERIMENT_3B.md)): the targeted probes reproduced 8 verifier gaps that the maintainers had **already fixed** (known-defect reproduction), and found **0 new defects**. The standalone-product thesis is closed ([closure and reopen conditions](docs/product/PROJECT_CLOSURE.md)). Nothing here claims defect discovery.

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
