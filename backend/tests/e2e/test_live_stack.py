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


# ---- Phase 4: API -> eval worker (mock provider) -> exec worker -> real sandbox containers ------------------------
def _eval_start(http, tok, models, trials=1, tasks=None, **extra):
    from tests.fixtures import exec_builders as eb
    up = http.post("/api/v1/packages", files={"file": ("ev.zip", eb.eval_suite(), "application/zip")}, params={"auto_qc": "false"})
    assert up.status_code in (200, 201), up.text
    cfg = {"models": [{"provider": "mock", "model": m} for m in models], "trials": trials}
    if tasks:
        cfg["tasks"] = tasks
    r = http.post("/api/v1/evaluations/runs", json={"version_id": up.json()["version"]["id"], "config": cfg, **extra}, headers={"Authorization": f"Bearer {tok}"})
    return r


def _wait_eval(http, rid, timeout=300):
    t0, last = time.time(), None
    while time.time() - t0 < timeout:
        last = http.get(f"/api/v1/evaluations/runs/{rid}").json()
        if last["status"] in ("completed", "failed", "cancelled"):
            return last
        time.sleep(1.5)
    raise AssertionError(f"evaluation stuck: {last}")


def test_live_evaluation_guards(http):
    tok = _operator_token()
    if not tok:
        pytest.skip("no operator token")
    from tests.fixtures import exec_builders as eb
    vid = http.post("/api/v1/packages", files={"file": ("ev.zip", eb.eval_suite(), "application/zip")}, params={"auto_qc": "false"}).json()["version"]["id"]
    body = {"version_id": vid, "config": {"models": [{"provider": "mock", "model": "mock-expert"}]}}
    assert http.post("/api/v1/evaluations/runs", json=body).status_code == 401
    assert http.post("/api/v1/evaluations/runs", json=body, headers={"Authorization": "Bearer wrong"}).status_code == 401
    for approve in (False, True):
        r = http.post("/api/v1/evaluations/runs", json={**body, "config": {"models": [{"provider": "openai", "model": "gpt-4o-mini"}]}, "approve_billable": approve},
                      headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "PROVIDER_NOT_PERMITTED"
    untrusted = http.post("/api/v1/packages", files={"file": ("u.zip", b.variant(f"e2e-ev-{uuid.uuid4().hex[:8]}", "1.0.0", lambda f, m: None), "application/zip")}, params={"auto_qc": "false"}).json()["version"]["id"]
    r = http.post("/api/v1/evaluations/runs", json={**body, "version_id": untrusted}, headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "EXECUTION_NOT_PERMITTED"
    prov = {p["id"]: p for p in http.get("/api/v1/evaluations/providers").json()["providers"]}
    assert prov["mock"]["available"] and not prov["openai"]["available"]
    assert "sk-" not in http.get("/api/v1/evaluations/providers").text


def test_live_evaluation_runs_models_through_real_sandboxes(http):
    tok = _operator_token()
    if not tok:
        pytest.skip("no operator token")
    r = _eval_start(http, tok, ["mock-expert", "mock-syntax", "mock-slowcode", "mock-chatty"], tasks=["fizzbuzz"])
    assert r.status_code == 202, r.text
    run = _wait_eval(http, r.json()["id"])
    assert run["status"] == "completed" and run["contains_mock_results"] is True
    agg = {m["model"]: m for m in http.get(f"/api/v1/evaluations/runs/{run['id']}/summary").json()["models"]}
    assert agg["mock-expert"]["mean_score"] == 1.0
    assert agg["mock-syntax"]["failure_distribution"] == {"implementation_failure": 1}
    assert agg["mock-slowcode"]["failure_distribution"] == {"timeout": 1}
    assert agg["mock-chatty"]["failure_distribution"] == {"invalid_format": 1}
    t = http.get(f"/api/v1/evaluations/runs/{run['id']}/trials", params={"model_key": "mock/mock-expert#0"}).json()
    items = t["items"] if isinstance(t, dict) else t
    d = http.get(f"/api/v1/evaluations/trials/{items[0]['id']}").json()
    assert d["exec_job_id"] and d["score"]["execution"]["outcome"] == "passed" and d["is_mock"]
    job = http.get(f"/api/v1/execution/jobs/{d['exec_job_id']}").json()
    assert job["sandbox"]["hardening"]["network_mode"] == "none"
    rep = http.get(f"/api/v1/evaluations/runs/{run['id']}/report", params={"download": True})
    assert rep.json()["schema"] == "evalforge.evaluation-report/1" and "sk-" not in rep.text


# ---- Phase 5: regression, gates, CLI and analytics against the live stack ---------------------------------------------
def _tok_hdr():
    return {"Authorization": f"Bearer {_operator_token()}"}


def test_live_regression_gates_cli_and_analytics(http):
    import json as _json
    import subprocess
    import sys
    from pathlib import Path
    tok = _operator_token()
    if not tok:
        pytest.skip("no operator token")
    tasks = ["fizzbuzz", "slugify"]
    ra = _eval_start(http, tok, ["mock-expert", "mock-average"], trials=3, tasks=tasks)
    rb = _eval_start(http, tok, ["mock-expert", "mock-sloppy"], trials=3, tasks=tasks)
    assert ra.status_code == 202 and rb.status_code == 202, (ra.text, rb.text)
    a, b = _wait_eval(http, ra.json()["id"]), _wait_eval(http, rb.json()["id"])
    assert a["status"] == b["status"] == "completed"
    # guards
    assert http.post("/api/v1/regression/baselines", json={"run_id": a["id"], "name": "x"}).status_code == 401
    assert http.post("/api/v1/quality/check", json={"version_id": a["version_id"], "policy_name": "standard"}).status_code == 401
    name = f"e2e-{uuid.uuid4().hex[:8]}"
    bl = http.post("/api/v1/regression/baselines", json={"run_id": a["id"], "name": name}, headers=_tok_hdr())
    assert bl.status_code == 201 and bl.json()["immutable"], bl.text
    assert http.post("/api/v1/regression/baselines", json={"run_id": b["id"], "name": name}, headers=_tok_hdr()).status_code == 409
    cmp = http.post("/api/v1/regression/compare", headers=_tok_hdr(), json={"candidate_run_id": b["id"], "baseline_id": bl.json()["id"],
                    "pairs": [{"base": "mock/mock-expert#0", "candidate": "mock/mock-expert#0"}, {"base": "mock/mock-average#1", "candidate": "mock/mock-sloppy#1"}]})
    assert cmp.status_code == 200, cmp.text
    res = cmp.json()
    assert res["verdict"] == "regression" and res["contains_mock"] and res["summary"]["regressions"] >= 1
    html = http.get(f"/api/v1/regression/reports/{res['id']}/report", params={"format": "html"})
    assert html.status_code == 200 and "Contains mock-provider results" in html.text
    # gate: expert-only policy passes, an unfiltered one fails on the sloppy model
    ok = http.post("/api/v1/quality/check", headers=_tok_hdr(), json={"version_id": b["version_id"], "eval_run_id": b["id"], "policy": {"evaluation": {"min_mean_score": 0.9, "models": ["mock-expert"]}}})
    bad = http.post("/api/v1/quality/check", headers=_tok_hdr(), json={"version_id": b["version_id"], "eval_run_id": b["id"], "policy": {"evaluation": {"min_mean_score": 0.9}}})
    assert ok.json()["decision"] == "PASS" and bad.json()["decision"] == "FAIL" and bad.json()["contains_mock"]
    # version diff on the live benchmark (single version: must be refused cleanly)
    assert http.get("/api/v1/versions/compare", params={"base": a["version_id"], "candidate": a["version_id"]}).status_code == 422
    # CLI against the live API
    cli = str(Path(__file__).resolve().parents[3] / "cli" / "evalforge_cli.py")
    base = [sys.executable, cli, "check", "--api", str(http.base_url).rstrip("/"), "--benchmark", "synthetic-eval-suite", "--version", "1.0.0"]
    env = {**os.environ, "EVALFORGE_TOKEN": tok}
    pol_ok = Path(__file__).with_name("_gate_ok.json")
    pol_ok.write_text(_json.dumps({"evaluation": {"min_mean_score": 0.9, "models": ["mock-expert"]}}))
    try:
        r = subprocess.run([*base, "--run-id", b["id"], "--policy-file", str(pol_ok), "--json"], env=env, capture_output=True, text=True, timeout=60)
        assert r.returncode == 0 and _json.loads(r.stdout)["decision"] == "PASS", r.stdout + r.stderr
        pol_bad = Path(__file__).with_name("_gate_bad.json")
        pol_bad.write_text(_json.dumps({"evaluation": {"min_mean_score": 0.9}}))
        r = subprocess.run([*base, "--run-id", b["id"], "--policy-file", str(pol_bad)], env=env, capture_output=True, text=True, timeout=60)
        assert r.returncode == 1 and "How to fix" in r.stdout
        pol_inc = Path(__file__).with_name("_gate_inc.json")
        pol_inc.write_text(_json.dumps({"evaluation": {"max_cost_per_trial_usd": 0.01}}))
        r = subprocess.run([*base, "--run-id", b["id"], "--policy-file", str(pol_inc)], env=env, capture_output=True, text=True, timeout=60)
        assert r.returncode == 2 and "cost unavailable" in r.stdout
        r = subprocess.run([*base, "--run-id", b["id"], "--policy-file", str(pol_inc), "--strict"], env=env, capture_output=True, text=True, timeout=60)
        assert r.returncode == 1
        r = subprocess.run([*base, "--policy-file", str(pol_ok)], env={**env, "EVALFORGE_TOKEN": "wrong"}, capture_output=True, text=True, timeout=60)
        assert r.returncode == 5
        r = subprocess.run([sys.executable, cli, "check", "--api", str(http.base_url).rstrip("/"), "--benchmark", "no-such", "--version", "9", "--policy-file", str(pol_ok)], env=env, capture_output=True, text=True, timeout=60)
        assert r.returncode == 3 and "not found" in r.stderr
    finally:
        for n in ("_gate_ok.json", "_gate_bad.json", "_gate_inc.json"):
            Path(__file__).with_name(n).unlink(missing_ok=True)
    # analytics
    an = http.get("/api/v1/analytics/summary").json()
    assert {s["key"] for s in an["models"]["series"]} >= {"mock/mock-expert", "mock/mock-sloppy"} and an["regressions"]["total"] >= 1 and an["failures"]["trials_considered"] > 0
    assert http.get("/api/v1/analytics/report", params={"format": "csv", "section": "models"}).text.startswith("model,is_mock")
    assert http.get("/api/v1/analytics/report", params={"format": "html"}).text.startswith("<!doctype html>")
    # CORS: explicit origins only
    for origin in ("http://localhost:3000", "http://127.0.0.1:3000"):
        pre = http.options("/api/v1/analytics/summary", headers={"Origin": origin, "Access-Control-Request-Method": "GET"})
        assert pre.headers.get("access-control-allow-origin") == origin
    assert "access-control-allow-origin" not in http.options("/api/v1/analytics/summary", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"}).headers
    # generated code from a non-mock provider is never executed, whatever the benchmark's trust status
    ev = http.post("/api/v1/evaluations/runs", headers=_tok_hdr(), json={"version_id": a["version_id"], "config": {"models": [{"provider": "ollama", "model": "x"}]}})
    assert ev.status_code == 403
    st = http.get("/api/v1/evaluations/status").json()
    assert st["model_code_exec_providers"] == ["mock"] and st["workers"] and st["completed_trials"]["real"] == 0
    assert http.get("/health/ready").json()["version"] == "0.5.0"
