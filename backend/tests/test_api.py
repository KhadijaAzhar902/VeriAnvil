import os

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base, get_db
from app.main import app as fastapi_app
import app.models  # noqa: F401


@pytest.fixture()
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with Session() as s:
            yield s

    fastapi_app.dependency_overrides[get_db] = override
    yield TestClient(fastapi_app)
    fastapi_app.dependency_overrides.clear()


def test_live(client):
    assert client.get("/health/live").json() == {"status": "ok"}


def test_ready_reports_degraded_without_redis(client, monkeypatch):
    import app.api.routes as routes

    class Boom:
        @staticmethod
        def from_url(*a, **k):
            raise ConnectionError("no redis")

    monkeypatch.setattr(routes.redis, "Redis", Boom)
    r = client.get("/health/ready")
    assert r.status_code == 503
    assert r.json()["detail"]["checks"]["database"] == "ok"
    assert r.json()["detail"]["checks"]["redis"].startswith("error")


def test_benchmark_lifecycle_and_stats(client):
    empty = client.get("/api/v1/stats/overview").json()
    assert empty["benchmarks"] == 0 and empty["recent_runs"] == []

    r = client.post("/api/v1/benchmarks", json={"name": "b1", "tasks": [{"slug": "t1", "title": "T1"}]})
    assert r.status_code == 201
    bid = r.json()["id"]
    assert r.json()["task_count"] == 1

    assert client.post("/api/v1/runs", json={"benchmark_id": bid}).json()["status"] == "queued"
    assert len(client.get(f"/api/v1/benchmarks/{bid}/tasks").json()) == 1

    stats = client.get("/api/v1/stats/overview").json()
    assert (stats["benchmarks"], stats["tasks"], stats["runs"]) == (1, 1, 1)
    assert stats["runs_by_status"] == [{"key": "queued", "count": 1}]


def test_validation_and_404(client):
    assert client.post("/api/v1/benchmarks", json={"name": ""}).status_code == 422
    dup = {"name": "x", "tasks": [{"slug": "a", "title": "A"}, {"slug": "a", "title": "B"}]}
    assert client.post("/api/v1/benchmarks", json=dup).status_code == 422
    assert client.post("/api/v1/runs", json={"benchmark_id": "00000000-0000-0000-0000-000000000000"}).status_code == 404
    assert client.get("/api/v1/benchmarks/00000000-0000-0000-0000-000000000000").status_code == 404


def test_metrics(client):
    assert client.get("/metrics").status_code == 200

