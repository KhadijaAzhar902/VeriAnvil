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


# ---- Phase 3 ---------------------------------------------------------------------------------------------------
import inspect as pyinspect  # noqa: E402

from sqlalchemy import select  # noqa: E402

from app.models import ExecutionResult, Finding  # noqa: E402
from tests import exec_cases as ec  # noqa: E402
from tests.exec_support import attach  # noqa: E402
from tests.fixtures import exec_builders as eb  # noqa: E402


@pytest.mark.parametrize("case", [getattr(ec, n) for n in dir(ec) if n.startswith("case_")], ids=lambda c: c.__name__)
def test_execution_workflow_on_postgres(pg_env, monkeypatch, case):
    attach(pg_env, monkeypatch)
    case(pg_env, monkeypatch) if "monkeypatch" in pyinspect.signature(case).parameters else case(pg_env)


def test_phase2_data_survives_0003(pg_database):
    url, upgrade = pg_database
    upgrade("0002")
    eng = create_engine(url)
    bid, vid, rid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(timezone.utc)
    with eng.begin() as c:
        cols = [r[0] for r in c.execute(text("select column_name from information_schema.columns where table_name='benchmark_versions'"))]
        assert "runtime_verdict" not in cols
        c.execute(text("INSERT INTO benchmarks (id, created_at, name, version, description, source, config, verdict) VALUES (:i,:n,'keep','1.0.0','','upload','{}','GO')"), {"i": bid, "n": now})
        c.execute(text("INSERT INTO benchmark_versions (id, created_at, benchmark_id, version, sha256, size_bytes, uncompressed_bytes, file_count, task_count, original_filename, manifest, verdict, storage_key) "
                       "VALUES (:i,:n,:b,'1.0.0',:h,1,1,1,1,'k.zip','{}','GO','k')"), {"i": vid, "n": now, "b": bid, "h": "a" * 64})
        c.execute(text("INSERT INTO evaluation_runs (id, created_at, benchmark_id, version_id, kind, status, verdict, summary) VALUES (:i,:n,:b,:v,'qc','completed','GO','{}')"),
                  {"i": rid, "n": now, "b": bid, "v": vid})
    upgrade("head")
    with eng.connect() as c:
        row = c.execute(text("select b.verdict, b.runtime_verdict, v.verdict, v.runtime_verdict, v.sha256 from benchmarks b join benchmark_versions v on v.benchmark_id=b.id")).one()
        assert tuple(row) == ("GO", None, "GO", None, "a" * 64)
        assert c.execute(text("select verdict, config from evaluation_runs")).one()[0] == "GO"
        c.execute(text("update evaluation_runs set verdict='INCONCLUSIVE'"))  # widened column accepts the new verdict


def test_partial_unique_index_allows_one_active_runtime_run(pg_env, monkeypatch):
    attach(pg_env, monkeypatch)
    vid = pg_env.upload(eb.good(), auto_qc="false").json()["version"]["id"]
    rid = pg_env.exec.post("/runs", {"version_id": vid, "repeats": 1}).json()["id"]
    with pg_env.Session() as db:
        run = db.get(EvaluationRun, uuid.UUID(rid))
        db.add(EvaluationRun(benchmark_id=run.benchmark_id, version_id=run.version_id, kind="oracle", status="queued"))
        with pytest.raises(IntegrityError):
            db.commit()


def test_concurrent_workers_run_each_job_exactly_once(pg_env, monkeypatch):
    from app.execution.governor import LocalGovernor
    attach(pg_env, monkeypatch, governor=LocalGovernor(100, 10**6, 10**6))
    vid = pg_env.upload(eb.good(), auto_qc="false").json()["version"]["id"]
    rid = uuid.UUID(pg_env.exec.post("/runs", {"version_id": vid, "repeats": 1}).json()["id"])
    ids = list(pg_env.exec.queue)
    barrier, results = threading.Barrier(len(ids) * 3), []

    def worker(jid):
        barrier.wait(timeout=20)
        results.append(pg_env.exec.service.execute_job(uuid.UUID(jid), pg_env.exec.runner, pg_env.exec.governor, session_factory=pg_env.Session))

    ts = [threading.Thread(target=worker, args=(j,)) for j in ids for _ in range(3)]  # every message delivered three times
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert results.count("skipped") == len(ids) * 2 and len(pg_env.exec.runner.calls) == len(ids)
    run = pg_env.client.get(f"/api/v1/execution/runs/{rid}").json()
    assert run["status"] == "completed" and run["verdict"] == "PASS"
    with pg_env.Session() as db:
        assert {j.attempts for j in db.scalars(select(ExecutionResult).where(ExecutionResult.run_id == rid))} == {1}


def test_concurrent_finalize_writes_findings_once(pg_env, monkeypatch):
    attach(pg_env, monkeypatch)
    _, rid = pg_env.exec.run_fixture("synthetic-exec-weak-verifier", repeats=1)
    rid = uuid.UUID(rid)
    with pg_env.Session() as db:
        n = db.query(Finding).filter(Finding.run_id == rid).count()
        db.execute(text("update evaluation_runs set status='running' where id=:i"), {"i": rid})  # crash between last job and finalize
        db.execute(text("delete from findings where run_id=:i"), {"i": rid})
        db.commit()
    wins, barrier = [], threading.Barrier(6)

    def fin():
        with pg_env.Session() as db:
            barrier.wait(timeout=10)
            wins.append(pg_env.exec.service.finalize_if_done(db, rid))

    ts = [threading.Thread(target=fin) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sum(wins) == 1
    with pg_env.Session() as db:
        assert db.query(Finding).filter(Finding.run_id == rid).count() == n >= 1


# ---- Phase 4 ---------------------------------------------------------------------------------------------------
from tests import eval_cases as evc  # noqa: E402
from tests.eval_support import attach_eval  # noqa: E402


@pytest.mark.parametrize("case", [getattr(evc, n) for n in dir(evc) if n.startswith("case_")], ids=lambda c: c.__name__)
def test_evaluation_workflow_on_postgres(pg_env, monkeypatch, case):
    attach_eval(pg_env, monkeypatch)
    case(pg_env, monkeypatch) if "monkeypatch" in pyinspect.signature(case).parameters else case(pg_env)


def test_phase3_data_survives_0004(pg_database):
    url, upgrade = pg_database
    upgrade("0003")
    eng = create_engine(url)
    bid, rid = uuid.uuid4(), uuid.uuid4()
    now = datetime.now(timezone.utc)
    with eng.begin() as c:
        c.execute(text("INSERT INTO benchmarks (id, created_at, name, version, description, source, config) VALUES (:i,:n,'keep','1.0.0','','upload','{}')"), {"i": bid, "n": now})
        c.execute(text("INSERT INTO evaluation_runs (id, created_at, benchmark_id, kind, status, verdict, summary, config) VALUES (:i,:n,:b,'oracle','completed','PASS','{}','{}')"), {"i": rid, "n": now, "b": bid})
    upgrade("head")
    with eng.connect() as c:
        assert c.execute(text("select verdict from evaluation_runs")).scalar() == "PASS"
        assert c.execute(text("select count(*) from eval_trials")).scalar() == 0 and c.execute(text("select count(*) from prompt_templates")).scalar() == 0


def test_concurrent_workers_call_each_provider_once(pg_env, monkeypatch):
    from app.llm.mock import MockProvider
    calls = []

    class Counting(MockProvider):
        def complete(self, req):
            calls.append(req.trial_key)
            return super().complete(req)
    attach_eval(pg_env, monkeypatch, {"mock": Counting()})
    vid = pg_env.upload(eb.eval_suite(), auto_qc="false").json()["version"]["id"]
    pg_env.ev.post("/runs", {"version_id": vid, "config": {"models": [{"provider": "mock", "model": "mock-expert"}], "trials": 1, "tasks": ["fizzbuzz", "ports"]}})
    ids = list(pg_env.ev.q.trial)
    pg_env.ev.q.trial.clear()
    barrier, results = threading.Barrier(len(ids) * 4), []

    def worker(tid):
        barrier.wait(timeout=20)
        results.append(pg_env.ev.service.run_trial(uuid.UUID(tid), pg_env.ev.limiter, session_factory=pg_env.Session, enqueue_exec=lambda j: 0))

    ts = [threading.Thread(target=worker, args=(i,)) for i in ids for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(calls) == len(ids) and results.count("skipped") == len(ids) * 3 and results.count("executing") == len(ids)


def test_concurrent_eval_finalize_has_one_winner(pg_env, monkeypatch):
    attach_eval(pg_env, monkeypatch)
    _, rid = pg_env.ev.start([("mock", "mock-expert")], tasks=["fizzbuzz"])
    rid = uuid.UUID(rid)
    with pg_env.Session() as db:
        db.execute(text("update evaluation_runs set status='running', summary='{}' where id=:i"), {"i": rid})
        db.commit()
    wins, barrier = [], threading.Barrier(6)

    def fin():
        with pg_env.Session() as db:
            barrier.wait(timeout=10)
            wins.append(pg_env.ev.service.finalize_eval_if_done(db, rid))

    ts = [threading.Thread(target=fin) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sum(wins) == 1


# ---- Phase 5 ----------------------------------------------------------------------------------------------------------
from app.models import EvalBaseline, QualityCheck, RegressionReport  # noqa: E402
from tests import intel_cases as ic  # noqa: E402


@pytest.mark.parametrize("case", [getattr(ic, n) for n in dir(ic) if n.startswith("case_")], ids=lambda c: c.__name__)
def test_regression_intelligence_on_postgres(pg_env, monkeypatch, case):
    attach_eval(pg_env, monkeypatch)
    case(pg_env, monkeypatch)


def test_phase4_data_survives_0005(pg_database):
    url, upgrade = pg_database
    upgrade("0004")
    eng = create_engine(url)
    bid, rid = uuid.uuid4(), uuid.uuid4()
    now = datetime.now(timezone.utc)
    with eng.begin() as c:
        c.execute(text("INSERT INTO benchmarks (id, created_at, name, version, description, source, config) VALUES (:i,:n,'keep','1.0.0','','upload','{}')"), {"i": bid, "n": now})
        c.execute(text("INSERT INTO evaluation_runs (id, created_at, benchmark_id, kind, status, summary, config) VALUES (:i,:n,:b,'model_eval','completed','{}','{}')"), {"i": rid, "n": now, "b": bid})
    upgrade("head")
    with eng.connect() as c:
        assert c.execute(text("select kind from evaluation_runs")).scalar() == "model_eval"
        for t in ("eval_baselines", "quality_policies", "quality_checks", "regression_reports"):
            assert c.execute(text(f"select count(*) from {t}")).scalar() == 0


def test_concurrent_baseline_creation_has_one_winner_and_compares_agree(pg_env, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    attach_eval(pg_env, monkeypatch)
    _, run_a = pg_env.ev.start([ic.E, ic.A], trials=2)
    _, run_b = pg_env.ev.start([ic.E, ic.S], trials=2)

    def create(_):
        return ic.api(pg_env, "post", "/regression/baselines", {"run_id": run_a, "name": "race"}).status_code
    with ThreadPoolExecutor(8) as ex:
        codes = sorted(ex.map(create, range(8)))
    assert codes == [201] + [409] * 7
    with pg_env.Session() as db:
        assert db.query(EvalBaseline).count() == 1 and db.query(EvalBaseline).filter_by(is_default=True).count() == 1
    bl = pg_env.client.get("/api/v1/regression/baselines").json()[0]
    body = {"candidate_run_id": run_b, "baseline_id": bl["id"]}

    def compare(_):
        r = ic.api(pg_env, "post", "/regression/compare", body)
        return r.status_code, r.json()["pairs"], r.json()["summary"]
    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(compare, range(8)))
    assert all(r[0] == 200 and r[1] == results[0][1] and r[2] == results[0][2] for r in results)
    with pg_env.Session() as db:
        assert db.query(RegressionReport).count() == 8  # every request was recorded exactly once


def test_concurrent_policy_creation_and_checks(pg_env, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    attach_eval(pg_env, monkeypatch)
    vid, run = pg_env.ev.start([ic.E], trials=2)
    cfg = {"evaluation": {"min_mean_score": 0.5}}

    def mk(_):
        r = ic.api(pg_env, "post", "/quality/policies", {"name": "race", "config": cfg})
        return r.status_code, r.json().get("version")
    with ThreadPoolExecutor(6) as ex:
        out = list(ex.map(mk, range(6)))
    assert {o[0] for o in out} == {201} and {o[1] for o in out} == {1}  # identical content => one immutable version, however many racers
    with pg_env.Session() as db:
        from app.models import QualityPolicy
        assert db.query(QualityPolicy).filter_by(name="race").count() == 1
    def chk(_):
        return ic.api(pg_env, "post", "/quality/check", {"version_id": vid, "eval_run_id": run, "policy": cfg}).json()["decision"]
    with ThreadPoolExecutor(8) as ex:
        assert set(ex.map(chk, range(16))) == {"PASS"}
    with pg_env.Session() as db:
        assert db.query(QualityCheck).count() == 16
