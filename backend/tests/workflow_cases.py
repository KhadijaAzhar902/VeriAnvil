"""Backend-agnostic end-to-end workflow assertions, shared by the SQLite suite and the PostgreSQL integration suite."""
import json

from sqlalchemy import select, update

from app.models import EvaluationRun, Finding
from app.qc import service as qc
from tests.fixtures import builders as b


def case_upload_to_report(env):
    r = env.upload(b.suspicious_verifier(), name="suspicious.zip")
    assert r.status_code == 201, r.text
    body = r.json()
    assert not body["deduplicated"] and body["enqueued"] and body["run"]["status"] == "queued"
    assert body["version"]["sha256"] and len(body["version"]["sha256"]) == 64 and body["version"]["file_count"] > 5
    run_id, bid, vid = body["run"]["id"], body["benchmark"]["id"], body["version"]["id"]

    assert env.client.get(f"/api/v1/runs/{run_id}").json()["status"] == "queued"
    assert env.client.get(f"/api/v1/runs/{run_id}/report").status_code == 409  # not completed yet
    assert env.drain() == ["completed"]

    run = env.client.get(f"/api/v1/runs/{run_id}").json()
    assert run["status"] == "completed" and run["verdict"] == "NO-GO" and run["attempts"] == 1
    assert run["progress_done"] == run["progress_total"] > 30
    assert run["summary"]["verdict"]["policy_version"] == "verdict-1" and run["summary"]["verdict"]["reasons"]

    page = env.client.get(f"/api/v1/runs/{run_id}/findings").json()
    assert page["total"] == len(page["items"]) > 10
    sevs = [f["severity"] for f in page["items"]]
    order = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}
    assert sevs == sorted(sevs, key=lambda s: -order[s])  # severity-sorted
    assert page["items"][0]["remediation"] and page["items"][0]["rule_id"].startswith("EF-")

    only_high = env.client.get(f"/api/v1/runs/{run_id}/findings", params={"severity": ["high"], "confidence": "confirmed"}).json()
    assert 0 < only_high["total"] < page["total"] and all(f["severity"] == "high" and f["confidence"] == "confirmed" for f in only_high["items"])
    cat = env.client.get(f"/api/v1/runs/{run_id}/findings", params={"category": ["verifier", "security"], "q": "assert"}).json()
    assert cat["total"] >= 1 and all(f["category"] in ("verifier", "security") for f in cat["items"])

    rep = env.client.get(f"/api/v1/runs/{run_id}/report", params={"download": True})
    assert rep.status_code == 200 and "attachment" in rep.headers["content-disposition"]
    doc = json.loads(rep.text)
    assert doc["schema"] == "evalforge.qc-report/1" and doc["verdict"]["value"] == "NO-GO"
    assert doc["package"]["sha256"] == body["version"]["sha256"] and len(doc["findings"]) == page["total"]
    assert doc["limitations"] and doc["summary"]["coverage"]["requirements_total"] == 6

    bench = env.client.get(f"/api/v1/benchmarks/{bid}").json()
    assert bench["verdict"] == "NO-GO" and bench["versions"][0]["id"] == vid
    assert bench["versions"][0]["verdict"] == "NO-GO" and bench["versions"][0]["latest_run_status"] == "completed"
    assert len(env.client.get(f"/api/v1/benchmarks/{bid}/tasks", params={"version_id": vid}).json()) == 2

    stats = env.client.get("/api/v1/stats/overview").json()
    assert stats["findings"] == page["total"] and {"key": "NO-GO", "count": 1} in stats["verdicts"]
    assert stats["runs_by_status"] == [{"key": "completed", "count": 1}] and stats["top_rules"]
    return run_id


def case_idempotency_and_versions(env):
    first = env.upload(b.valid_package()).json()
    again = env.upload(b.valid_package()).json()
    assert again["deduplicated"] and again["version"]["id"] == first["version"]["id"]
    assert again["run"]["id"] == first["run"]["id"]                      # same QC run, not a new one
    assert {str(x) for x in env.queue} == {first["run"]["id"]}                # re-delivery of the same run, never a second run
    assert sorted(env.drain()) == ["completed", "skipped"]                    # duplicate delivery is a no-op
    assert env.client.post("/api/v1/runs", json={"version_id": first["version"]["id"]}).json()["id"] == first["run"]["id"]
    assert env.client.get(f"/api/v1/runs/{first['run']['id']}").json()["verdict"] == "GO"
    assert env.drain() == []                                                  # completed run: nothing re-enqueued

    # same id+version, different bytes -> conflict (versions are immutable)
    clash = env.upload(b.valid_package() + b"")  # identical bytes: still dedup
    assert clash.status_code == 201 and clash.json()["deduplicated"]
    import io, zipfile
    zin = zipfile.ZipFile(io.BytesIO(b.valid_package()))
    files = {n: zin.read(n) for n in zin.namelist()}
    files["README.md"] = b"changed"
    assert env.upload(b.make_zip(files)).status_code == 409

    # next version of the same benchmark
    v2 = env.upload(b.regressed_v110()).json()
    assert not v2["deduplicated"] and v2["benchmark"]["id"] == first["benchmark"]["id"] and v2["benchmark"]["version_count"] == 2
    env.drain()
    bench = env.client.get(f"/api/v1/benchmarks/{first['benchmark']['id']}").json()
    assert [v["version"] for v in bench["versions"]] == ["1.1.0", "1.0.0"]
    assert [v["verdict"] for v in bench["versions"]] == ["REVIEW", "GO"]
    assert bench["verdict"] == "REVIEW"  # benchmark verdict follows the latest version


def case_execution_is_idempotent_and_failures_are_recorded(env):
    body = env.upload(b.valid_package()).json()
    run_id = body["run"]["id"]
    import uuid
    rid = uuid.UUID(run_id)
    assert qc.execute_qc_run(rid, session_factory=env.Session) == "completed"
    assert qc.execute_qc_run(rid, session_factory=env.Session) == "skipped"   # duplicate delivery is a no-op
    with env.Session() as db:
        assert db.get(EvaluationRun, rid).attempts == 1

    # missing package file => permanent failure, recorded, then requeue is possible
    body = env.upload(b.regressed_v110()).json()
    import os
    from app.core.config import get_settings
    os.unlink(os.path.join(get_settings().package_storage_dir, body["version"]["sha256"] + ".zip"))
    assert env.drain() == ["skipped", "failed"]   # run1 already done; run2 hits the missing archive
    rid2 = uuid.UUID(body["run"]["id"])
    qc.execute_qc_run(rid2, session_factory=env.Session)
    run = env.client.get(f"/api/v1/runs/{rid2}").json()
    assert run["status"] == "failed" and "missing" in run["error"]
    assert env.client.get(f"/api/v1/runs/{rid2}/report").status_code == 409
    rq = env.client.post(f"/api/v1/runs/{rid2}/requeue")
    assert rq.status_code == 200 and rq.json()["status"] == "queued" and rq.json()["error"] is None
    assert env.client.post(f"/api/v1/runs/{run_id}/requeue").status_code == 409  # completed runs cannot be requeued


def case_stale_running_run_is_taken_over(env):
    import uuid
    from datetime import timedelta
    from app.models import utcnow
    body = env.upload(b.valid_package()).json()
    rid = uuid.UUID(body["run"]["id"])
    with env.Session() as db:   # simulate a worker that died mid-run long ago
        db.execute(update(EvaluationRun).where(EvaluationRun.id == rid).values(status="running", started_at=utcnow() - timedelta(hours=1), attempts=1))
        db.commit()
    assert qc.execute_qc_run(rid, session_factory=env.Session) == "completed"
    with env.Session() as db:
        r = db.get(EvaluationRun, rid)
        assert r.status == "completed" and r.attempts == 2
    # a *fresh* running run is not stolen
    body2 = env.upload(b.regressed_v110()).json()
    rid2 = uuid.UUID(body2["run"]["id"])
    with env.Session() as db:
        db.execute(update(EvaluationRun).where(EvaluationRun.id == rid2).values(status="running", started_at=utcnow()))
        db.commit()
    assert qc.execute_qc_run(rid2, session_factory=env.Session) == "skipped"


def case_reexecution_does_not_duplicate_findings(env):
    import uuid
    body = env.upload(b.missing_parts()).json()
    rid = uuid.UUID(body["run"]["id"])
    env.drain()
    with env.Session() as db:
        n1 = len(db.scalars(select(Finding).where(Finding.run_id == rid)).all())
        db.execute(update(EvaluationRun).where(EvaluationRun.id == rid).values(status="queued"))
        db.commit()
    qc.execute_qc_run(rid, session_factory=env.Session)
    with env.Session() as db:
        n2 = len(db.scalars(select(Finding).where(Finding.run_id == rid)).all())
    assert n1 == n2 > 0


def case_malformed_packages_get_findings_not_crashes(env):
    for builder in (b.malformed_manifest, b.missing_parts, b.bad_rubric, b.broken_deps, b.secrets_and_hazards):
        r = env.upload(builder())
        assert r.status_code == 201, (builder.__name__, r.text)
    assert set(env.drain()) == {"completed"}
    runs = env.client.get("/api/v1/runs").json()
    assert len(runs) == 5 and all(r["verdict"] == "NO-GO" for r in runs)
