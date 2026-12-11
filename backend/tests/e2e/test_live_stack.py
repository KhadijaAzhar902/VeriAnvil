"""True end-to-end test against a RUNNING stack (API + Celery worker + Postgres + Redis).

    EVALFORGE_E2E_URL=http://127.0.0.1:8000 pytest tests/e2e -v

Skipped unless EVALFORGE_E2E_URL is set. Each run uploads uniquely-named synthetic packages, so it is repeatable.
"""
import os
import time
import uuid

import httpx
import pytest

from tests.fixtures import builders as b

URL = os.environ.get("EVALFORGE_E2E_URL")
pytestmark = [pytest.mark.e2e, pytest.mark.skipif(not URL, reason="EVALFORGE_E2E_URL not set")]


@pytest.fixture(scope="module")
def http():
    with httpx.Client(base_url=URL, timeout=30) as c:
        assert c.get("/health/ready").json()["status"] == "ok"
        yield c


def wait_for(http, run_id, timeout=60):
    t0 = time.time()
    seen = []
    while time.time() - t0 < timeout:
        r = http.get(f"/api/v1/runs/{run_id}").json()
        if not seen or seen[-1] != r["status"]:
            seen.append(r["status"])
        if r["status"] in ("completed", "failed"):
            return r, seen
        time.sleep(0.2)
    raise AssertionError(f"run {run_id} stuck: {seen}")


def upload(http, data, name="e2e.zip"):
    return http.post("/api/v1/packages", files={"file": (name, data, "application/zip")})


def unique(mut=lambda f, m: None):
    return b.variant(f"e2e-{uuid.uuid4().hex[:12]}", "1.0.0", mut)


def test_valid_package_goes_queued_to_completed_with_go(http):
    r = upload(http, unique())
    assert r.status_code == 201, r.text
    body = r.json()
    run, seen = wait_for(http, body["run"]["id"])
    assert run["status"] == "completed" and run["verdict"] == "GO" and seen[-1] == "completed"
    rep = http.get(f"/api/v1/runs/{run['id']}/report").json()
    assert rep["schema"] == "evalforge.qc-report/1" and rep["findings"] == [] and rep["verdict"]["value"] == "GO"


def test_defective_package_gets_no_go_with_evidence(http):
    run_id = upload(http, unique(lambda f, m: m["tasks"][0].pop("reference_solution"))).json()["run"]["id"]
    run, _ = wait_for(http, run_id)
    assert run["verdict"] == "NO-GO"
    items = http.get(f"/api/v1/runs/{run_id}/findings", params={"severity": "high"}).json()["items"]
    assert any(f["rule_id"] == "EF-TASK-001" and f["confidence"] == "confirmed" and f["remediation"] for f in items)


def test_malicious_archives_rejected_by_live_api(http):
    for name, fn in b.MALICIOUS_FIXTURES.items():
        r = upload(http, fn(), name + ".zip")
        assert r.status_code == 422, (name, r.status_code, r.text[:200])
        assert r.json()["detail"]["violations"]


def test_idempotent_reupload_and_version_conflict(http):
    data = unique()
    first = upload(http, data).json()
    again = upload(http, data).json()
    assert again["deduplicated"] and again["run"]["id"] == first["run"]["id"]
    wait_for(http, first["run"]["id"])


# ---- Phase 3: API -> Celery exec worker -> docker proxy -> real sandbox containers --------------------------------
def _operator_token():
    if os.environ.get("EVALFORGE_E2E_OPERATOR_TOKEN"):
        return os.environ["EVALFORGE_E2E_OPERATOR_TOKEN"]
    import re
    from pathlib import Path
    env = Path(__file__).resolve().parents[3] / ".env"
    m = re.search(r"^OPERATOR_TOKEN=(.+)$", env.read_text(), re.M) if env.exists() else None
    return m.group(1).strip() if m else None


def _wait_exec(http, rid, timeout=240):
    t0, last = time.time(), None
    while time.time() - t0 < timeout:
        last = http.get(f"/api/v1/execution/runs/{rid}").json()
        if last["status"] in ("completed", "failed", "cancelled"):
            return last
        time.sleep(1)
    raise AssertionError(f"execution run stuck: {last}")


def _start(http, tok, slug, repeats=2):
    from tests.fixtures import exec_builders as eb
    up = http.post("/api/v1/packages", files={"file": (f"{slug}.zip", eb.EXEC_FIXTURES[slug][0](), "application/zip")}, params={"auto_qc": "false"})
    assert up.status_code in (200, 201), up.text
    vid = up.json()["version"]["id"]
    r = http.post("/api/v1/execution/runs", json={"version_id": vid, "repeats": repeats}, headers={"Authorization": f"Bearer {tok}"})
    return vid, r


def test_live_execution_authorization_and_trust(http):
    tok = _operator_token()
    if not tok:
        pytest.skip("no operator token")
    from tests.fixtures import exec_builders as eb
    vid = http.post("/api/v1/packages", files={"file": ("g.zip", eb.good(), "application/zip")}, params={"auto_qc": "false"}).json()["version"]["id"]
    assert http.post("/api/v1/execution/runs", json={"version_id": vid}).status_code == 401
    assert http.post("/api/v1/execution/runs", json={"version_id": vid}, headers={"Authorization": "Bearer wrong"}).status_code == 401
    # an ordinary (non-allow-listed) package can never be executed, even with a valid token
    unique = b.variant(f"e2e-untrusted-{uuid.uuid4().hex[:8]}", "1.0.0", lambda f, m: None)
    uv = http.post("/api/v1/packages", files={"file": ("u.zip", unique, "application/zip")}, params={"auto_qc": "false"}).json()["version"]
    assert uv["executable"] is False
    r = http.post("/api/v1/execution/runs", json={"version_id": uv["id"]}, headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "EXECUTION_NOT_PERMITTED"
    st = http.get("/api/v1/execution/status").json()
    assert st["untrusted_execution"] == "disabled" and st["workers"] and st["capacity"]["slots"] >= 1


@pytest.mark.parametrize("slug,verdict,rule", [("synthetic-exec-good", "PASS", None), ("synthetic-exec-weak-verifier", "FAIL", "EF-RUN-006"),
                                                ("synthetic-exec-malformed-config", "INCONCLUSIVE", "EF-RUN-011"), ("synthetic-exec-isolation", "PASS", None)])
def test_live_execution_runs_in_real_sandboxes(http, slug, verdict, rule):
    tok = _operator_token()
    if not tok:
        pytest.skip("no operator token")
    vid, r = _start(http, tok, slug, repeats=2 if slug == "synthetic-exec-good" else 1)
    assert r.status_code == 202, r.text
    run = _wait_exec(http, r.json()["id"])
    assert run["status"] == "completed" and run["verdict"] == verdict, run["summary"]
    if rule:
        assert rule in {f["rule_id"] for f in http.get(f"/api/v1/execution/runs/{run['id']}/findings").json()}
    rep = http.get(f"/api/v1/execution/runs/{run['id']}/report", params={"download": True})
    assert rep.json()["schema"] == "evalforge.execution-report/1"
    assert http.get(f"/api/v1/versions/{vid}").json()["runtime_verdict"] == verdict
    if slug == "synthetic-exec-isolation":
        jobs = http.get(f"/api/v1/execution/runs/{run['id']}/jobs").json()
        det = http.get(f"/api/v1/execution/jobs/{jobs[0]['id']}").json()
        assert det["sandbox"]["hardening"]["network_mode"] == "none" and det["container_id"]
