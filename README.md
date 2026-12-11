# EvalForge

Distributed AI benchmarking and quality-control platform. **Status: Phase 1 (foundation).** No QC engine, sandbox executor or LLM evaluation exists yet; the UI shows real (currently mostly empty) backend data.

## Stack
FastAPI · SQLAlchemy 2 + Alembic · PostgreSQL 16 · Celery + Redis 7 · Next.js 15 (TypeScript, Tailwind 4) · Prometheus · Docker Compose · pytest · GitHub Actions.

## Quick start
```powershell
copy .env.example .env        # then edit the password
docker compose up -d --build  # migrations run automatically in the backend container
docker compose exec backend python -m app.seed   # optional: one synthetic example benchmark
```
| Service | URL |
|---|---|
| Web UI | http://localhost:3000 |
| API docs | http://localhost:8000/docs |
| Readiness | http://localhost:8000/health/ready |
| Metrics | http://localhost:8000/metrics |
| Prometheus | http://localhost:9090 |

Postgres and Redis are published on host ports 5433 / 6380 (127.0.0.1 only). Use `127.0.0.1`, not `localhost`, in host-side URLs: on Windows `localhost` can resolve to IPv6 and hang.

## Backend development (outside Docker)
```powershell
cd backend
py -3.12 -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m uvicorn app.main:app --reload
.\.venv\Scripts\python -m pytest
```
Tests run on in-memory SQLite (models use portable types; JSONB on PostgreSQL). Python 3.12 is used because 3.15 is a pre-release.

## Frontend development
`cd frontend; npm ci; npm run dev` (set `NEXT_PUBLIC_API_URL` if the API is not on :8000).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
