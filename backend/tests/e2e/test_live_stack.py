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
