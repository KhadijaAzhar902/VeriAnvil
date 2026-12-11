"""End-to-end workflow on SQLite (fast). The same cases run on PostgreSQL in tests/integration."""
import pytest

from tests import workflow_cases as wc


@pytest.mark.parametrize("case", [getattr(wc, n) for n in dir(wc) if n.startswith("case_")], ids=lambda c: c.__name__)
def test_workflow(env, case):
    case(env)


def test_progress_and_states_visible_between_queue_and_completion(env):
    from tests.fixtures import builders as b
    body = env.upload(b.valid_package()).json()
    assert body["run"]["status"] == "queued" and body["run"]["progress_done"] == 0
    assert env.client.get("/api/v1/stats/overview").json()["runs_by_status"] == [{"key": "queued", "count": 1}]


def test_auto_qc_can_be_disabled_and_run_created_manually(env):
    from tests.fixtures import builders as b
    body = env.upload(b.valid_package(), auto_qc=False).json()
    assert body["run"] is None and env.queue == []
    r = env.client.post("/api/v1/runs", json={"version_id": body["version"]["id"]})
    assert r.status_code == 201 and r.json()["status"] == "queued" and len(env.queue) == 1
    assert env.client.post("/api/v1/runs", json={"benchmark_id": body["benchmark"]["id"]}).json()["id"] == r.json()["id"]
    assert env.client.post("/api/v1/runs", json={"version_id": body["version"]["id"], "kind": "oracle"}).status_code == 422


def test_broker_down_leaves_run_queued_and_reports_it(env, monkeypatch):
    import app.api.routes as routes
    from tests.fixtures import builders as b
    monkeypatch.setattr(routes, "_dispatch", lambda run: False)
    body = env.upload(b.valid_package()).json()
    assert body["enqueued"] is False and body["run"]["status"] == "queued"


def test_transient_errors_are_retried_then_failed(env, monkeypatch):
    """Celery task wrapper: bounded retries, then a recorded failure."""
    import uuid
    from app.qc import service, tasks
    from tests.fixtures import builders as b
    body = env.upload(b.valid_package()).json()
    rid = uuid.UUID(body["run"]["id"])

    calls = {"n": 0}

    def flaky(run_id, session_factory=None):
        calls["n"] += 1
        raise service.QCTransientError("db blip")

    monkeypatch.setattr(tasks, "execute_qc_run", flaky)
    monkeypatch.setattr(tasks, "mark_failed", lambda r, msg: service.mark_failed(r, msg, session_factory=env.Session))
    tasks.celery_app.conf.task_always_eager = True
    tasks.celery_app.conf.task_eager_propagates = False
    res = tasks.run_qc.apply(args=[str(rid)])
    assert calls["n"] == tasks.MAX_RETRIES + 1                    # initial try + bounded retries
    assert res.get() == "failed"
    run = env.client.get(f"/api/v1/runs/{rid}").json()
    assert run["status"] == "failed" and "gave up after" in run["error"]
