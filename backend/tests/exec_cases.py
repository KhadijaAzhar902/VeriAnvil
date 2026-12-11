"""Backend-agnostic execution workflow cases (FakeRunner), shared by the SQLite suite and the PostgreSQL integration suite."""
from sqlalchemy import select, update

from app.models import BenchmarkVersion, EvaluationRun, ExecutionResult, Finding, utcnow
from tests.fixtures import builders as b
from tests.fixtures import exec_builders as eb


def _run(env, rid):
    return env.exec.get(f"/runs/{rid}").json()


def _rules(env, rid):
    return {f["rule_id"] for f in env.exec.get(f"/runs/{rid}/findings").json()}


def case_good_package_passes_and_keeps_static_verdict_separate(env):
    vid, rid = env.exec.run_fixture("synthetic-exec-good", repeats=2)
    run = _run(env, rid)
    assert run["status"] == "completed" and run["verdict"] == "PASS" and run["progress_done"] == run["progress_total"] == 10
    assert "not a proof" in run["summary"]["verdict"]["explanation"] and run["summary"]["verdict"]["disclaimer"]
    assert _rules(env, rid) == set()
    v = env.client.get(f"/api/v1/versions/{vid}").json()
    assert v["runtime_verdict"] == "PASS" and v["verdict"] is None  # static QC was not run: the two verdicts are independent
    assert v["executable"] is True and v["latest_runtime_run_id"] == rid
    jobs = env.exec.get(f"/runs/{rid}/jobs").json()
    assert {j["outcome"] for j in jobs if j["control_id"] == ""} == {"passed"}
    assert {j["outcome"] for j in jobs if j["control_id"]} == {"tests_failed"}


def case_wrong_reference_solution_fails(env):
    _, rid = env.exec.run_fixture("synthetic-exec-bad-oracle", repeats=1)
    assert _run(env, rid)["verdict"] == "FAIL" and "EF-RUN-001" in _rules(env, rid)


def case_weak_verifier_is_detected(env):
    _, rid = env.exec.run_fixture("synthetic-exec-weak-verifier", repeats=1)
    assert _run(env, rid)["verdict"] == "FAIL" and "EF-RUN-006" in _rules(env, rid)


def case_invalid_control_is_inconclusive_not_success(env):
    _, rid = env.exec.run_fixture("synthetic-exec-invalid-control", repeats=1)
    run = _run(env, rid)
    assert run["verdict"] == "INCONCLUSIVE" and "EF-RUN-007" in _rules(env, rid)
    assert run["summary"]["tasks"]["add"]["controls"]["syntax-error"]["state"] == "invalid"


def case_flaky_oracle_detected_by_repeats(env):
    def script(spec, files):
        from tests.exec_support import frame, result
        i = int(next(v for k, v in files.items() if k == "job.json") and __import__("json").loads(files["job.json"])["env"]["EVALFORGE_REPEAT_INDEX"])
        sol = next(v.decode() for k, v in files.items() if k.endswith("solution.py"))
        if "return a - b" in sol:
            return result(frame(files, failed=("test_add",)))
        return result(frame(files, failed=("test_flaky",) if i == 1 else ()))
    env.exec.runner.script = script
    _, rid = env.exec.run_fixture("synthetic-exec-flaky", repeats=3)
    assert _run(env, rid)["verdict"] == "FAIL" and "EF-RUN-005" in _rules(env, rid)


def case_environment_failure_is_never_a_successful_control(env):
    from tests.exec_support import faithful_script
    from app.execution.spec import SandboxResult

    def script(spec, files):
        sol = next(v.decode() for k, v in files.items() if k.endswith("solution.py"))
        if sol == eb.CONTROL_NO_BUZZ:
            return SandboxResult(infra_error="daemon unavailable")
        return faithful_script(spec, files)
    env.exec.runner.script = script
    _, rid = env.exec.run_fixture("synthetic-exec-good", repeats=1)
    run = _run(env, rid)
    assert run["status"] == "completed" and run["verdict"] == "INCONCLUSIVE"
    jobs = env.exec.get(f"/runs/{rid}/jobs").json()
    assert all(j["attempts"] <= 3 for j in jobs)


def case_infra_retries_are_bounded(env):
    from app.execution.spec import SandboxResult
    env.exec.runner.script = lambda spec, files: SandboxResult(infra_error="docker daemon unreachable")
    _, rid = env.exec.run_fixture("synthetic-exec-bad-oracle", repeats=1)
    run = _run(env, rid)
    jobs = env.exec.get(f"/runs/{rid}/jobs").json()
    assert run["status"] == "completed" and run["verdict"] == "INCONCLUSIVE"
    assert all(j["outcome"] == "infra_error" and 1 <= j["attempts"] <= 3 for j in jobs), jobs
    assert "EF-RUN-010" in _rules(env, rid)


def case_duplicate_delivery_is_idempotent(env):
    vid = env.upload(eb.good(), name="g.zip", auto_qc="false").json()["version"]["id"]
    rid = env.exec.post("/runs", {"version_id": vid, "repeats": 1}).json()["id"]
    first = list(env.exec.queue)
    env.exec.queue.extend(first)  # the broker redelivers every message
    env.exec.queue.extend(first)
    env.exec.drain()
    assert len(env.exec.runner.calls) == len(first) == 5  # each job executed exactly once
    with env.Session() as db:
        assert {j.attempts for j in db.scalars(select(ExecutionResult).where(ExecutionResult.run_id == __import__('uuid').UUID(rid)))} == {1}
        assert db.query(Finding).filter(Finding.run_id == __import__('uuid').UUID(rid)).count() == 0
    assert _run(env, rid)["verdict"] == "PASS"


def case_run_creation_is_idempotent(env):
    vid = env.upload(eb.good(), name="g.zip", auto_qc="false").json()["version"]["id"]
    a = env.exec.post("/runs", {"version_id": vid, "repeats": 1}).json()
    b2 = env.exec.post("/runs", {"version_id": vid, "repeats": 5}).json()
    assert a["id"] == b2["id"] and a["created"] and not b2["created"]
    with env.Session() as db:
        assert db.query(EvaluationRun).filter(EvaluationRun.kind == "oracle").count() == 1


def case_concurrent_finalize_has_one_winner(env):
    vid, rid = env.exec.run_fixture("synthetic-exec-weak-verifier", repeats=1)
    import uuid
    svc = env.exec.service
    with env.Session() as db:
        n = db.query(Finding).filter(Finding.run_id == uuid.UUID(rid)).count()
        assert n >= 1
        assert svc.finalize_if_done(db, uuid.UUID(rid)) is False  # already finalized: loser
        assert db.query(Finding).filter(Finding.run_id == uuid.UUID(rid)).count() == n


def case_stale_running_job_is_taken_over_after_worker_crash(env):
    import uuid
    from datetime import timedelta
    vid = env.upload(eb.good(), name="g.zip", auto_qc="false").json()["version"]["id"]
    rid = env.exec.post("/runs", {"version_id": vid, "repeats": 1}).json()["id"]
    env.exec.queue.clear()  # all messages lost
    with env.Session() as db:
        j = db.scalars(select(ExecutionResult).where(ExecutionResult.run_id == uuid.UUID(rid))).first()
        j.status, j.started_at, j.attempts = "running", utcnow() - timedelta(hours=2), 1  # a worker died mid-job
        db.commit()
    r = env.exec.post(f"/runs/{rid}/requeue")
    assert r.status_code == 200 and r.json()["requeued"] == 5
    env.exec.drain()
    assert _run(env, rid)["verdict"] == "PASS"


def case_cancel_marks_queued_jobs_and_run(env):
    vid = env.upload(eb.good(), name="g.zip", auto_qc="false").json()["version"]["id"]
    rid = env.exec.post("/runs", {"version_id": vid, "repeats": 1}).json()["id"]
    assert env.exec.post(f"/runs/{rid}/cancel").status_code == 200
    env.exec.drain()
    run = _run(env, rid)
    assert run["status"] == "cancelled" and run["verdict"] is None and not env.exec.runner.calls
    assert env.exec.post(f"/runs/{rid}/cancel").status_code == 409
    # a new run may be started once the previous one is no longer active
    assert env.exec.post("/runs", {"version_id": vid, "repeats": 1}).json()["created"] is True


def case_no_capacity_defers_without_consuming_attempts(env):
    from app.execution.governor import LocalGovernor
    env.exec.governor.lim["slots"] = 0
    vid = env.upload(eb.good(), name="g.zip", auto_qc="false").json()["version"]["id"]
    rid = env.exec.post("/runs", {"version_id": vid, "repeats": 1}).json()["id"]
    env.exec.tasks.run_job.apply(args=[env.exec.queue.pop(0)])
    assert len(env.exec.deferred) == 1 and not env.exec.runner.calls
    env.exec.governor.lim["slots"] = 6
    env.exec.queue.extend(env.exec.queue_backlog if hasattr(env.exec, "queue_backlog") else [])
    env.exec.drain()
    jobs = env.exec.get(f"/runs/{rid}/jobs").json()
    assert all(j["attempts"] == 1 for j in jobs if j["status"] == "completed")


def case_malformed_config_is_inconclusive_and_starts_no_container(env):
    vid, rid = env.exec.run_fixture("synthetic-exec-malformed-config", repeats=1)
    run = _run(env, rid)
    assert run["verdict"] == "INCONCLUSIVE" and "EF-RUN-011" in _rules(env, rid) and not env.exec.runner.calls
    msgs = " ".join(f["message"] for f in env.exec.get(f"/runs/{rid}/findings").json())
    assert "never pulled" in msgs and "platform maximums" in msgs and "numpy" in msgs


def case_untrusted_package_cannot_execute(env):
    vid = env.upload(b.valid_package(), name="p.zip", auto_qc="false").json()["version"]["id"]
    v = env.client.get(f"/api/v1/versions/{vid}").json()
    assert v["executable"] is False and "allowlist" in v["execution_block_reason"]
    r = env.exec.post("/runs", {"version_id": vid})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "EXECUTION_NOT_PERMITTED"
    with env.Session() as db:
        assert db.query(ExecutionResult).count() == 0 and db.query(EvaluationRun).filter(EvaluationRun.kind == "oracle").count() == 0
    assert not env.exec.runner.calls


def case_authorization(env, monkeypatch):
    vid = env.upload(eb.good(), name="g.zip", auto_qc="false").json()["version"]["id"]
    assert env.exec.post("/runs", {"version_id": vid}, token=None).status_code == 401
    assert env.exec.post("/runs", {"version_id": vid}, token="wrong").status_code == 401
    assert env.exec.post("/runs", {"version_id": vid}, token=None).status_code == 401
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "operator_token", "")
    r = env.exec.post("/runs", {"version_id": vid}, token="anything")
    assert r.status_code == 503 and r.json()["detail"]["code"] == "EXECUTION_DISABLED"
    assert env.exec.get("/status").status_code == 200  # reads stay open
    with env.Session() as db:
        assert db.query(ExecutionResult).count() == 0


def case_archive_tampering_is_caught_before_execution(env):
    from app.ingest.service import storage_path
    vid = env.upload(eb.good(), name="g.zip", auto_qc="false").json()["version"]["id"]
    with env.Session() as db:
        sha = db.get(BenchmarkVersion, __import__("uuid").UUID(vid)).sha256
    rid = env.exec.post("/runs", {"version_id": vid, "repeats": 1}).json()["id"]
    p = storage_path(sha)
    p.write_bytes(p.read_bytes() + b"tamper")  # stored object no longer matches its checksum
    env.exec.drain()
    jobs = env.exec.get(f"/runs/{rid}/jobs").json()
    assert not env.exec.runner.calls and {j["outcome"] for j in jobs} == {"config_error"}
    assert "checksum" in jobs[0]["error"] and _run(env, rid)["verdict"] == "INCONCLUSIVE"
    p.write_bytes(eb.good())  # restore for other tests using the shared storage dir


def case_report_download(env):
    _, rid = env.exec.run_fixture("synthetic-exec-weak-verifier", repeats=1)
    r = env.exec.get(f"/runs/{rid}/report?download=true")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    doc = r.json()
    assert doc["schema"] == "evalforge.execution-report/1" and doc["runtime"]["verdict"] == "FAIL" and doc["jobs"] and doc["findings"] and doc["caveats"]
    assert "static_qc" in doc and doc["benchmark"]["sha256"]


def case_runtime_rules_catalogue_is_exposed(env):
    r = env.client.get("/api/v1/rules").json()
    ids = {x["id"] for x in r["runtime_rules"]}
    assert ids == {f"EF-RUN-{i:03d}" for i in range(1, 15)} and all(x["id"].startswith("EF-ENG") or x["id"].startswith("EF-") for x in r["rules"])
    assert not (ids & {x["id"] for x in r["rules"]})
