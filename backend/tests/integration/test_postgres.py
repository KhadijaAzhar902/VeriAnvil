"""Runs against a real PostgreSQL built from the Alembic migrations (not create_all)."""
import threading
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models import Base, EvaluationRun
from app.qc import service as qc
from tests import workflow_cases as wc
from tests.fixtures import builders as b

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("case", [getattr(wc, n) for n in dir(wc) if n.startswith("case_")], ids=lambda c: c.__name__)
def test_workflow_on_postgres(pg_env, case):
    case(pg_env)


def test_migrated_schema_matches_models(pg_database):
    url, upgrade = pg_database
    upgrade("head")
    insp = inspect(create_engine(url))
    assert set(Base.metadata.tables) <= set(insp.get_table_names())
    for name, table in Base.metadata.tables.items():
        db_cols = {c["name"] for c in insp.get_columns(name)}
        assert {c.name for c in table.columns} == db_cols, name
    cols = {c["name"]: str(c["type"]) for c in insp.get_columns("findings")}
    assert cols["evidence"] == "JSONB" and "code" not in cols and "rule_id" in cols
    idx = {i["name"] for i in insp.get_indexes("evaluation_runs")}
    assert "uq_active_qc_run" in idx


def test_phase1_data_survives_migration(pg_database):
    url, upgrade = pg_database
    upgrade("0001")
    eng = create_engine(url)
    bid, rid, fid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(timezone.utc)
    with eng.begin() as c:
        c.execute(text("INSERT INTO benchmarks (id, created_at, name, version, description, source, config) VALUES (:i,:n,'old','0.1.0','', 'synthetic','{}')"), {"i": bid, "n": now})
        c.execute(text("INSERT INTO evaluation_runs (id, created_at, benchmark_id, kind, status, summary) VALUES (:i,:n,:b,'qc','succeeded','{}')"), {"i": rid, "n": now, "b": bid})
        c.execute(text("INSERT INTO findings (id, created_at, run_id, category, severity, code, message, evidence) VALUES (:i,:n,:r,'structural','low','OLD-1','m','{}')"), {"i": fid, "n": now, "r": rid})
    upgrade("head")
    with eng.connect() as c:
        assert c.execute(text("select status from evaluation_runs")).scalar() == "completed"
        row = c.execute(text("select rule_id, confidence, fingerprint from findings")).one()
        assert row.rule_id == "OLD-1" and row.confidence == "confirmed" and row.fingerprint == str(fid)


def test_unique_partial_index_blocks_duplicate_active_runs_but_not_failed(pg_env):
    version_id = pg_env.upload(b.valid_package()).json()["version"]["id"]
    run = pg_env.client.get("/api/v1/runs").json()[0]
    with pg_env.Session() as db:
        dup = EvaluationRun(benchmark_id=run["benchmark_id"], version_id=version_id, kind="qc", status="queued", ruleset_version=run["ruleset_version"])
        db.add(dup)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        db.execute(text("update evaluation_runs set status='failed' where id=:i"), {"i": run["id"]})
        db.commit()
        db.add(EvaluationRun(benchmark_id=run["benchmark_id"], version_id=version_id, kind="qc", status="queued", ruleset_version=run["ruleset_version"]))
        db.commit()  # allowed now: previous run failed


def test_concurrent_create_qc_run_yields_one_run(pg_env):
    version_id = pg_env.upload(b.valid_package(), auto_qc=False).json()["version"]["id"]
    from app.models import BenchmarkVersion
    results, errors = [], []
    barrier = threading.Barrier(8)

    def worker():
        try:
            with pg_env.Session() as db:
                v = db.get(BenchmarkVersion, uuid.UUID(version_id))
                barrier.wait(timeout=10)
                run, created = qc.create_qc_run(db, v)
                results.append((run.id, created))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    ts = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors, errors
    assert len({rid for rid, _ in results}) == 1 and sum(1 for _, c in results if c) == 1


def test_concurrent_workers_execute_a_run_exactly_once(pg_env):
    body = pg_env.upload(b.missing_parts()).json()
    rid = uuid.UUID(body["run"]["id"])
    outcomes, barrier = [], threading.Barrier(6)

    def worker():
        barrier.wait(timeout=10)
        outcomes.append(qc.execute_qc_run(rid, session_factory=pg_env.Session))

    ts = [threading.Thread(target=worker) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(outcomes) == ["completed"] + ["skipped"] * 5
    run = pg_env.client.get(f"/api/v1/runs/{rid}").json()
    assert run["attempts"] == 1 and run["status"] == "completed"
    page = pg_env.client.get(f"/api/v1/runs/{rid}/findings").json()
    assert page["total"] == run["summary"]["counts"]["total"] > 0


def test_concurrent_identical_uploads_dedupe(pg_env):
    results, barrier = [], threading.Barrier(5)
    data = b.regressed_v110()

    def worker():
        barrier.wait(timeout=10)
        results.append(pg_env.upload(data))

    ts = [threading.Thread(target=worker) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert all(r.status_code == 201 for r in results), [r.text for r in results]
    assert len({r.json()["version"]["id"] for r in results}) == 1
    assert len(pg_env.client.get("/api/v1/benchmarks").json()) == 1
