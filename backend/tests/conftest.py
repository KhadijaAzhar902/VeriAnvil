import os
import tempfile
from types import SimpleNamespace

# Must happen before any `app` import: settings are cached on first use.
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ["CORS_ORIGINS"] = "http://localhost:3000,http://127.0.0.1:3000"
os.environ["PACKAGE_STORAGE_DIR"] = tempfile.mkdtemp(prefix="evalforge-test-packages-")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.db import Base, get_db  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402
from app.qc import service as qc_service  # noqa: E402


def make_env(engine, monkeypatch) -> SimpleNamespace:
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with Session() as s:
            yield s

    fastapi_app.dependency_overrides[get_db] = override
    queue: list = []
    import app.api.routes as routes
    monkeypatch.setattr(routes, "_dispatch", lambda run: queue.append(run.id) or True)

    def drain() -> list[str]:
        """Act as the Celery worker: execute everything that was enqueued."""
        results = []
        while queue:
            results.append(qc_service.execute_qc_run(queue.pop(0), session_factory=Session))
        return results

    def upload(data: bytes, name: str = "pkg.zip", **params):
        return client.post("/api/v1/packages", files={"file": (name, data, "application/zip")}, params=params)

    client = TestClient(fastapi_app)
    return SimpleNamespace(client=client, Session=Session, queue=queue, drain=drain, upload=upload)


@pytest.fixture()
def env(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield make_env(engine, monkeypatch)
    fastapi_app.dependency_overrides.clear()


@pytest.fixture()
def client(env):
    return env.client
