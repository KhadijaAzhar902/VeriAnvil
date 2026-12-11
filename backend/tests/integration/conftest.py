"""PostgreSQL integration fixtures: a throwaway database built by the real Alembic migrations."""
import os
import re
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.conftest import make_env


def _pg_url() -> str | None:
    if os.environ.get("EVALFORGE_TEST_PG_URL"):
        return os.environ["EVALFORGE_TEST_PG_URL"]
    env_file = Path(__file__).resolve().parents[3] / ".env"
    if env_file.exists():
        m = re.search(r"^DATABASE_URL=(postgresql.*)$", env_file.read_text(), re.M)
        if m:
            return m.group(1).strip()
    return None


def _alembic_cfg() -> Config:
    cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[2] / "migrations"))
    return cfg


@pytest.fixture(scope="session")
def pg_admin_url():
    url = _pg_url()
    if not url:
        pytest.skip("no PostgreSQL URL (set EVALFORGE_TEST_PG_URL)") if not os.environ.get("EVALFORGE_REQUIRE_PG") else pytest.fail("PostgreSQL required")
    try:
        eng = create_engine(url, connect_args={"connect_timeout": 3})
        with eng.connect() as c:
            c.execute(text("select 1"))
    except Exception as exc:  # noqa: BLE001
        if os.environ.get("EVALFORGE_REQUIRE_PG"):
            pytest.fail(f"PostgreSQL required but unreachable: {exc}")
        pytest.skip(f"PostgreSQL not reachable: {type(exc).__name__}")
    return url


@pytest.fixture()
def pg_database(pg_admin_url, monkeypatch):
    """Yield (url, upgrade_fn). Database is created empty; the test chooses the Alembic revision."""
    name = f"evalforge_test_{uuid.uuid4().hex[:10]}"
    admin = create_engine(pg_admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(pg_admin_url).set(database=name).render_as_string(hide_password=False)
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", url)

    def upgrade(rev: str = "head"):
        command.upgrade(_alembic_cfg(), rev)

    yield url, upgrade
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture()
def pg_env(pg_database, monkeypatch):
    url, upgrade = pg_database
    upgrade("head")
    engine = create_engine(url, pool_size=10)
    from app.main import app as fastapi_app
    yield make_env(engine, monkeypatch)
    fastapi_app.dependency_overrides.clear()
    engine.dispose()
