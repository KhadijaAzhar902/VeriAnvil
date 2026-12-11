"""Backend-agnostic Phase 5 workflow cases (SQLite suite + PostgreSQL integration suite). They run real evaluations with the mock provider."""
from sqlalchemy import select, update

from app.models import EvalBaseline, EvalTrial, QualityCheck, RegressionReport
from tests.exec_support import TOKEN
from tests.fixtures import builders as b

E, A, S, C = ("mock", "mock-expert"), ("mock", "mock-average"), ("mock", "mock-sloppy"), ("mock", "mock-chatty")


def api(env, method, path, body=None, token=TOKEN, **kw):
    h = {"Authorization": f"Bearer {token}"} if token else {}
    return getattr(env.client, method)(f"/api/v1{path}", **({"json": body} if body is not None else {}), headers=h, **kw)


def qc_version(env, vid):
    r = env.client.post("/api/v1/runs", json={"version_id": vid})
    assert r.status_code in (200, 201), r.text
    env.drain()


def case_version_diff_uses_stable_fingerprints(env, monkeypatch):
    v1 = env.upload(b.valid_package(), name="v1.zip").json()
    env.drain()
    v2 = env.upload(b.regressed_v110(), name="v2.zip").json()
    env.drain()
    base, cand = v1["version"]["id"], v2["version"]["id"]
    d = env.client.get("/api/v1/versions/compare", params={"base": base, "candidate": cand}).json()
    assert d["schema"] == "evalforge.version-diff/1" and d["base"]["version"] != d["candidate"]["version"] and d["missing"] and all("runtime" in m for m in d["missing"])  # QC exists; runtime validation was never run (reported, not hidden)
    c = d["counts"]
    assert c["new"] > 0 and c["unchanged"] >= 0 and c["new"] == len(d["findings"]["new"])
    both = {f["fingerprint"] for f in d["findings"]["new"]} & {f["fingerprint"] for f in d["findings"]["resolved"]}
    assert not both  # a finding is never both new and resolved
    # the same condition in both versions keeps its fingerprint: re-diffing in the other direction mirrors the result
    rev = env.client.get("/api/v1/versions/compare", params={"base": cand, "candidate": base}).json()
    assert {f["fingerprint"] for f in rev["findings"]["resolved"]} == {f["fingerprint"] for f in d["findings"]["new"]}
    assert {f["fingerprint"] for f in rev["findings"]["new"]} == {f["fingerprint"] for f in d["findings"]["resolved"]}
    assert {f["fingerprint"] for f in rev["findings"]["unchanged"]} == {f["fingerprint"] for f in d["findings"]["unchanged"]}
    assert any(t["task"] for t in d["tasks"]["changed"]) and any("rubric" in t["changed"] or "task specification" in t["changed"] for t in d["tasks"]["changed"])
    assert d["static_verdict"]["from"] and d["impact"] and all(i["evidence"] is not None for i in d["impact"])
    assert env.client.get("/api/v1/versions/compare", params={"base": base, "candidate": base}).status_code == 422
    other = env.upload(b.variant("synthetic-other", "1.0.0", lambda f, m: None), name="o.zip").json()["version"]["id"]
    assert env.client.get("/api/v1/versions/compare", params={"base": base, "candidate": other}).status_code == 422
    import uuid
    assert env.client.get("/api/v1/versions/compare", params={"base": base, "candidate": str(uuid.uuid4())}).status_code == 404


def case_version_diff_reports_missing_data(env, monkeypatch):
    a = env.upload(b.valid_package(), name="v1.zip", auto_qc="false").json()["version"]["id"]
    c = env.upload(b.regressed_v110(), name="v2.zip", auto_qc="false").json()["version"]["id"]
    resp = env.client.get("/api/v1/versions/compare", params={"base": a, "candidate": c})
    assert resp.status_code == 200, resp.text
    d = resp.json()
    assert len(d["missing"]) >= 2 and d["counts"] == {"new": 0, "resolved": 0, "unchanged": 0, "severity_changed": 0}
    assert any(i["level"] == "attention" and "missing" in i["text"] for i in d["impact"])  # absence of findings is not reported as "clean"


def case_baseline_is_immutable_and_regressions_are_detected(env, monkeypatch):
    vid, run_a = env.ev.start([E, A], trials=3)
    _, run_b = env.ev.start([E, S], trials=3)
    bid = env.client.get(f"/api/v1/evaluations/runs/{run_a}").json()["benchmark_id"]
    assert api(env, "post", "/regression/baselines", {"run_id": run_a, "name": "v1-baseline"}, token=None).status_code == 401
    r = api(env, "post", "/regression/baselines", {"run_id": run_a, "name": "v1-baseline", "note": "first good run"})
    assert r.status_code == 201, r.text
    base = r.json()
    assert base["immutable"] and base["is_default"] and base["contains_mock"] and base["scored_trials"] == 24 and len(base["content_hash"]) == 64
    assert api(env, "post", "/regression/baselines", {"run_id": run_b, "name": "v1-baseline"}).status_code == 409  # names are unique and immutable
    assert api(env, "post", "/regression/baselines", {"run_id": "00000000-0000-0000-0000-000000000000", "name": "x"}).status_code == 404
    # a run that has not finished cannot become a baseline
    _, pending = env.ev.start([E], trials=1, drain_now=False)
    assert api(env, "post", "/regression/baselines", {"run_id": pending, "name": "too-early"}).status_code == 409
    env.ev.drain()

    body = {"candidate_run_id": run_b, "baseline_id": base["id"], "pairs": [{"base": "mock/mock-expert#0", "candidate": "mock/mock-expert#0"}, {"base": "mock/mock-average#1", "candidate": "mock/mock-sloppy#1"}]}
    assert api(env, "post", "/regression/compare", body, token=None).status_code == 401
    res = api(env, "post", "/regression/compare", body).json()
    assert res["verdict"] == "regression" and res["contains_mock"] and res["compatibility"]["comparable"] and res["baseline"]["name"] == "v1-baseline"
    pairs = {p["model"]: p for p in res["pairs"]}
    assert pairs["mock-expert"]["summary"]["regression"] == 0 and pairs["mock-expert"]["summary"]["stable"] == 4
    sl = pairs["mock-sloppy"]
    assert sl["summary"]["regression"] >= 1 and sl["summary"]["compared_tasks"] == 4 and "mean_score" in sl["summary"]["metric_breaches"]
    reg_task = next(t for t in sl["tasks"] if t["status"] == "regression")
    assert reg_task["delta"] <= -0.1 and reg_task["base"]["n_scored"] == 3 and reg_task["candidate"]["n_scored"] == 3
    assert any(m["metric"] == "cost_per_trial_usd" and m["status"] == "unavailable" for m in sl["metrics"])  # simulated => no cost claim

    # Immutability: rewriting the source run does not change the baseline comparison
    with env.Session() as db:
        db.execute(update(EvalTrial).where(EvalTrial.run_id == __import__("uuid").UUID(run_a)).values(final_score=0.0))
        db.commit()
    again = api(env, "post", "/regression/compare", body).json()
    assert again["pairs"] == res["pairs"] and again["summary"] == res["summary"]
    live = api(env, "post", "/regression/compare", {**body, "baseline_id": None, "base_run_id": run_a}).json()
    assert live["pairs"] != res["pairs"]  # comparing against the (now altered) live run differs: the snapshot is what protects the baseline
    assert api(env, "post", "/regression/compare", {"candidate_run_id": run_b}).status_code == 422
    assert api(env, "post", "/regression/compare", {**body, "thresholds": {"bogus": 1}}).status_code == 422

    # default pointer is the only mutable part
    other = api(env, "post", "/regression/baselines", {"run_id": run_b, "name": "second", "make_default": False}).json()
    assert not other["is_default"]
    assert api(env, "post", f"/regression/baselines/{other['id']}/default", token=None).status_code == 401
    assert api(env, "post", f"/regression/baselines/{other['id']}/default").json()["is_default"]
    lst = {x["name"]: x for x in env.client.get("/api/v1/regression/baselines", params={"benchmark_id": bid}).json()}
    assert lst["second"]["is_default"] and not lst["v1-baseline"]["is_default"]

    # stored reports: list / get / downloads
    reps = env.client.get("/api/v1/regression/reports").json()
    assert len(reps) >= 3 and reps[0]["contains_mock"]
    rid = res["id"]
    assert env.client.get(f"/api/v1/regression/reports/{rid}").json()["verdict"] == "regression"
    j = env.client.get(f"/api/v1/regression/reports/{rid}/report", params={"format": "json"})
    assert j.json()["schema"] == "evalforge.regression/1" and "attachment" in j.headers["content-disposition"]
    h = env.client.get(f"/api/v1/regression/reports/{rid}/report", params={"format": "html"})
    assert h.headers["content-type"].startswith("text/html") and "Contains mock-provider results" in h.text and "regression" in h.text and "<script" not in h.text.lower()
    c = env.client.get(f"/api/v1/regression/reports/{rid}/report", params={"format": "csv"})
    assert c.text.splitlines()[0].startswith("model,task,status") and "regression" in c.text
    assert env.client.get(f"/api/v1/regression/reports/{rid}/report", params={"format": "pdf"}).status_code == 422


def case_incompatible_and_insufficient_runs_are_never_scored(env, monkeypatch):
    _, base_run = env.ev.start([E, A], trials=3)
    base = api(env, "post", "/regression/baselines", {"run_id": base_run, "name": "b"}).json()
    # different scoring assertions: scores are computed differently, so no comparison is made at all
    _, other = env.ev.start([E], trials=3, assertions=[{"id": "tests", "type": "tests_pass_ratio", "weight": 1.0}])
    r = api(env, "post", "/regression/compare", {"candidate_run_id": other, "baseline_id": base["id"]}).json()
    assert r["verdict"] == "incomparable" and r["pairs"] == [] and "assertions" in r["reason"] and r["summary"]["regressions"] == 0
    # one trial per task: not enough samples to claim anything
    _, thin = env.ev.start([E, A], trials=1)
    t = api(env, "post", "/regression/compare", {"candidate_run_id": thin, "baseline_id": base["id"]}).json()
    assert t["verdict"] == "inconclusive" and all(x["status"] == "insufficient_samples" for p in t["pairs"] for x in p["tasks"]) and "reason" in t
    # prompt comparison is allowed and labelled as such
    _, fenced = env.ev.start([E, A], trials=3, prompt={"name": "code-solution", "version": 2})
    p = api(env, "post", "/regression/compare", {"candidate_run_id": fenced, "baseline_id": base["id"]}).json()
    assert "prompt" in p["compatibility"]["differs"] and p["compatibility"]["comparable"]
    # provider failures are excluded, not scored as zero
    _, bad = env.ev.start([("mock", "mock-outage"), E], trials=3)
    o = api(env, "post", "/regression/compare", {"candidate_run_id": bad, "baseline_id": base["id"]}).json()
    assert [x["model"] for x in o["pairs"]] == ["mock-expert"] and o["unmatched_candidate"]


def case_quality_gates_decisions_and_records(env, monkeypatch):
    vid, good = env.ev.start([E], trials=2)
    _, weak = env.ev.start([S], trials=2)
    qc_version(env, vid)
    assert api(env, "post", "/quality/policies", {"name": "p", "config": {"evaluation": {"min_mean_score": 0.9}}}, token=None).status_code == 401
    bad = api(env, "post", "/quality/policies", {"name": "p", "config": {"evaluation": {"min_mean_score": 3}, "zzz": {}}})
    assert bad.status_code == 422 and len(bad.json()["detail"]["errors"]) == 2
    p1 = api(env, "post", "/quality/policies", {"name": "strict", "config": {"evaluation": {"min_mean_score": 0.9}, "static": {"max_critical_findings": 0}}}).json()
    same = api(env, "post", "/quality/policies", {"name": "strict", "config": {"static": {"max_critical_findings": 0}, "evaluation": {"min_mean_score": 0.9}}}).json()
    p2 = api(env, "post", "/quality/policies", {"name": "strict", "config": {"evaluation": {"min_mean_score": 0.95}}}).json()
    assert same["id"] == p1["id"] and p2["version"] == 2 and p1["version"] == 1  # identical content re-uses the immutable version
    names = {(x["name"], x["version"]) for x in env.client.get("/api/v1/quality/policies").json()}
    assert ("standard", 1) in names and ("strict", 2) in names

    ok = api(env, "post", "/quality/check", {"version_id": vid, "eval_run_id": good, "policy_name": "strict", "policy_version": 1}).json()
    assert ok["decision"] == "PASS" and ok["counts"]["FAIL"] == 0 and ok["contains_mock"] and ok["policy"]["version"] == 1 and ok["id"]
    fail = api(env, "post", "/quality/check", {"benchmark": "synthetic-eval-suite", "version": "1.0.0", "eval_run_id": weak, "policy_name": "strict", "policy_version": 1}).json()
    assert fail["decision"] == "FAIL" and "evaluation.min_mean_score" in fail["summary"]
    c = next(x for x in fail["checks"] if x["id"] == "evaluation.min_mean_score")
    assert c["status"] == "FAIL" and c["threshold"] == 0.9 and c["observed"]["mock/mock-sloppy"] < 0.9 and c["evidence"]
    # no evidence => INCONCLUSIVE, never PASS: runtime validation was never run for this version
    inc = api(env, "post", "/quality/check", {"version_id": vid, "policy": {"runtime": {"required": True}}}).json()
    assert inc["decision"] == "INCONCLUSIVE" and inc["checks"][0]["status"] == "INCONCLUSIVE" and inc["policy"]["name"] == "inline"
    # latest completed evaluation is used by default; no baseline => regression checks are inconclusive
    dflt = api(env, "post", "/quality/check", {"version_id": vid, "policy": {"regression": {"max_score_degradation": 0.1}}}).json()
    assert dflt["eval_run_id"] == weak and dflt["decision"] == "INCONCLUSIVE"
    # guards
    assert api(env, "post", "/quality/check", {"version_id": vid, "policy_name": "strict"}, token=None).status_code == 401
    assert api(env, "post", "/quality/check", {"version_id": vid}).status_code == 422
    assert api(env, "post", "/quality/check", {"version_id": vid, "policy_name": "nope"}).status_code == 404
    assert api(env, "post", "/quality/check", {"benchmark": "nope", "version": "1", "policy_name": "strict"}).status_code == 404
    assert api(env, "post", "/quality/check", {"version_id": vid, "policy": {"bogus": {"a": 1}}}).status_code == 422
    other = env.upload(b.valid_package(), name="v1.zip", auto_qc="false").json()["version"]["id"]
    assert api(env, "post", "/quality/check", {"version_id": other, "eval_run_id": good, "policy_name": "strict"}).status_code == 422  # run belongs to another version
    # not recorded when asked not to
    n = len(env.client.get("/api/v1/quality/checks").json())
    nr = api(env, "post", "/quality/check", {"version_id": vid, "policy_name": "strict", "record": False}).json()
    assert "id" not in nr and len(env.client.get("/api/v1/quality/checks").json()) == n
    hist = env.client.get("/api/v1/quality/checks").json()
    assert {h["decision"] for h in hist} >= {"PASS", "FAIL", "INCONCLUSIVE"}
    rid = ok["id"]
    assert env.client.get(f"/api/v1/quality/checks/{rid}").json()["decision"] == "PASS"
    assert "Quality gate report" in env.client.get(f"/api/v1/quality/checks/{rid}/report", params={"format": "html"}).text
    assert env.client.get(f"/api/v1/quality/checks/{rid}/report", params={"format": "csv"}).text.startswith("check,status")


def case_gate_with_baseline_degradation(env, monkeypatch):
    vid, run_a = env.ev.start([A], trials=3)
    _, run_b = env.ev.start([S], trials=3)
    api(env, "post", "/regression/baselines", {"run_id": run_a, "name": "avg"})
    pol = {"regression": {"max_score_degradation": 0.05, "max_regressed_tasks": 0, "thresholds": {"min_samples": 2}}}
    # the candidate is a different model: it is NOT silently compared with the baseline model
    r = api(env, "post", "/quality/check", {"version_id": vid, "eval_run_id": run_b, "policy": pol}).json()
    assert r["decision"] == "PASS" or r["decision"] == "INCONCLUSIVE"
    assert r["regression_verdict"] in ("inconclusive", "no_regression")
    same_model = api(env, "post", "/quality/check", {"version_id": vid, "eval_run_id": run_a, "policy": pol}).json()
    assert same_model["decision"] == "PASS" and same_model["regression_verdict"] == "no_regression"


def case_analytics_filters_and_reports(env, monkeypatch):
    vid, r1 = env.ev.start([E, A], trials=2)
    env.ev.start([E, S, C], trials=2)
    qc_version(env, vid)
    a = env.client.get("/api/v1/analytics/summary").json()
    assert a["schema"] == "evalforge.analytics/1" and {s["key"] for s in a["models"]["series"]} == {"mock/mock-expert", "mock/mock-average", "mock/mock-sloppy", "mock/mock-chatty"}
    ex = next(s for s in a["models"]["series"] if s["key"] == "mock/mock-expert")
    assert len(ex["points"]) == 2 and all(p["mean_score"] == 1.0 and p["n_scored"] == 8 and p["pass_rate"] == 1.0 for p in ex["points"]) and ex["is_mock"]
    assert a["failures"]["total"]["passed"] >= 16 and "invalid_format" in a["failures"]["total"] and a["failures"]["trials_considered"] == sum(a["failures"]["total"].values())
    assert a["quality"]["points"][0]["static_verdict"] and len(a["resources"]["evaluations"]) == 2 and a["resources"]["evaluations"][0]["trials"] == 16
    assert all(r["wall_clock_s"] is not None and r["sandbox_jobs"] >= 1 for r in a["resources"]["evaluations"])
    cfg = {(c["model"], c["prompt"]): c for c in a["configs"]["configs"]}
    assert cfg[("mock-expert", "code-solution@v1")]["runs"] == 2 and cfg[("mock-expert", "code-solution@v1")]["mean_score"] == 1.0
    assert a["configs"]["configs"][0]["mean_score"] >= a["configs"]["configs"][-1]["mean_score"]
    # filters
    f = env.client.get("/api/v1/analytics/models", params={"model": "mock-sloppy"}).json()
    assert [s["key"] for s in f["series"]] == ["mock/mock-sloppy"] and f["filters"]["model"] == "mock-sloppy"
    assert env.client.get("/api/v1/analytics/models", params={"provider": "openai"}).json()["series"] == []
    assert env.client.get("/api/v1/analytics/resources", params={"provider": "openai"}).json()["evaluations"] == []
    assert len(env.client.get("/api/v1/analytics/resources", params={"model": "mock-chatty"}).json()["evaluations"]) == 1
    assert env.client.get("/api/v1/analytics/models", params={"date_to": "2000-01-01T00:00:00Z"}).json()["series"] == []
    assert env.client.get("/api/v1/analytics/models", params={"date_from": "2000-01-01T00:00:00Z"}).json()["series"]
    assert env.client.get("/api/v1/analytics/models", params={"date_from": "2030-01-01T00:00:00Z", "date_to": "2020-01-01T00:00:00Z"}).status_code == 422
    assert env.client.get("/api/v1/analytics/quality", params={"version_id": vid}).json()["points"][0]["version_id"] == vid
    assert env.client.get("/api/v1/analytics/nope").status_code == 404
    # reports
    j = env.client.get("/api/v1/analytics/report", params={"format": "json"})
    assert j.json()["schema"] == "evalforge.analytics/1" and "attachment" in j.headers["content-disposition"]
    h = env.client.get("/api/v1/analytics/report", params={"format": "html", "model": "mock-expert"})
    assert h.text.startswith("<!doctype html>") and "Model performance" in h.text and "Contains mock-provider results" in h.text and "sk-" not in h.text
    csv = env.client.get("/api/v1/analytics/report", params={"format": "csv", "section": "models"})
    assert csv.headers["content-type"].startswith("text/csv") and csv.text.splitlines()[0].startswith("model,is_mock") and csv.text.count("\n") >= 5
    assert env.client.get("/api/v1/analytics/report", params={"format": "csv"}).status_code == 422
    for sec in ("quality", "failures", "regressions", "findings", "resources", "configs"):
        assert env.client.get("/api/v1/analytics/report", params={"format": "csv", "section": sec}).status_code == 200
    # regression frequency reflects stored comparisons and gate decisions
    base = api(env, "post", "/regression/baselines", {"run_id": r1, "name": "b"}).json()
    sl = env.ev.start([S], trials=2)[1]
    api(env, "post", "/regression/compare", {"candidate_run_id": sl, "baseline_id": base["id"], "pairs": [{"base": "mock/mock-average#1", "candidate": "mock/mock-sloppy#0"}]})
    api(env, "post", "/quality/check", {"version_id": vid, "policy": {"evaluation": {"min_mean_score": 0.99}}})
    rf = env.client.get("/api/v1/analytics/regressions").json()
    assert rf["total"] == 1 and rf["with_regression"] == 1 and rf["gate_decisions"] == {"FAIL": 1}
    fh = env.client.get("/api/v1/analytics/findings").json()
    assert fh["benchmarks"] == []  # a single version has no resolution history yet


def case_finding_resolution_history(env, monkeypatch):
    env.upload(b.regressed_v110(), name="v2.zip")
    env.drain()
    env.upload(b.valid_package(), name="v1.zip")  # "fix": the original version is uploaded later and therefore resolves the regressions
    env.drain()
    h = env.client.get("/api/v1/analytics/findings").json()["benchmarks"]
    assert len(h) == 1 and len(h[0]["steps"]) == 1
    s = h[0]["steps"][0]
    assert s["resolved"] > 0 and s["new"] == 0 and s["resolved_rules"] and s["open_after"] == s["unchanged"] + s["severity_changed"]


def case_evaluation_status_and_origins(env, monkeypatch):
    env.ev.start([E, C], trials=1)
    s = env.client.get("/api/v1/evaluations/status").json()
    assert s["runs_total"] == 1 and s["runs_by_status"] == {"completed": 1} and s["completed_trials"] == {"mock": 8, "real": 0}
    assert s["trials_by_category"]["passed"] == 4 and s["billable_enabled"] is False and s["latest_run"]["contains_mock"] is True
    assert s["model_code_exec_providers"] == ["mock"] and {p["id"] for p in s["providers"] if p["available"]} == {"mock"}
    for origin in ("http://localhost:3000", "http://127.0.0.1:3000"):
        r = env.client.options("/api/v1/evaluations/status", headers={"Origin": origin, "Access-Control-Request-Method": "GET"})
        assert r.headers["access-control-allow-origin"] == origin
    r = env.client.options("/api/v1/evaluations/status", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in r.headers
    from app.main import app as fastapi_app
    assert fastapi_app.version == "0.5.0"
    from app.core.config import Settings
    monkeypatch.delenv("CORS_ORIGINS")
    assert Settings(_env_file=None).cors_origin_list == ["http://localhost:3000", "http://127.0.0.1:3000"] and "*" not in Settings(_env_file=None).cors_origins


def case_generated_code_execution_is_restricted(env, monkeypatch):
    from app.core.config import get_settings
    from app.execution import tasks as ex_tasks
    from app.llm import registry
    from app.llm.mock import MockProvider
    from tests.fixtures import exec_builders as eb
    st = get_settings()
    monkeypatch.setattr(st, "ollama_base_url", "http://127.0.0.1:11434")  # configured, local, non-billable: passes the billable gate but not the code gate
    vid = env.upload(eb.eval_suite(), name="e.zip", auto_qc="false").json()["version"]["id"]
    cfg = {"models": [{"provider": "ollama", "model": "mock-expert"}], "tasks": ["fizzbuzz"]}
    r = env.ev.post("/runs", {"version_id": vid, "config": cfg})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "EXECUTION_NOT_PERMITTED" and "mock" in r.json()["detail"]["message"]
    with env.Session() as db:
        assert db.query(EvalTrial).count() == 0  # nothing was created, nothing was called, nothing can run
    # An operator may widen the list explicitly; the exec worker still re-checks per job, so narrowing it again stops execution.
    monkeypatch.setattr(st, "model_code_exec_providers", "mock,ollama")
    monkeypatch.setitem(registry._OVERRIDES, "ollama", MockProvider())
    rid = env.ev.post("/runs", {"version_id": vid, "config": cfg}).json()["id"]
    monkeypatch.setattr(st, "model_code_exec_providers", "mock")
    env.ev.drain()
    t = env.ev.trials(rid)[0]
    d = env.ev.trial(t["id"])
    assert ex_tasks._runner.calls == []  # the sandbox was never invoked for the unlisted provider
    assert d["status"] == "failed" and d["final_score"] is None and d["category"] == "infrastructure_error"  # an environment refusal is never scored as model quality
    assert d["score"]["execution"]["outcome"] == "config_error"
