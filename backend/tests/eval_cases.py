"""Backend-agnostic evaluation workflow cases (scripted sandbox, mock/scripted providers), shared by SQLite and PostgreSQL suites."""
import json
import uuid

from sqlalchemy import select

from app.llm.base import LLMResponse, ProviderError, Usage
from app.models import EvalTrial, EvaluationRun, ExecutionResult
from tests.eval_support import TOKEN
from tests.fixtures import builders as b
from tests.fixtures import exec_builders as eb

E = ("mock", "mock-expert")


def _cats(env, rid, model=None):
    return [t["category"] for t in env.ev.trials(rid, **({"model_key": model} if model else {}))]


def case_expert_scores_full_with_mock_labelling(env):
    _, rid = env.ev.start([E], trials=2)
    run = env.ev.get(f"/runs/{rid}").json()
    assert run["status"] == "completed" and run["contains_mock_results"] and run["progress_done"] == run["progress_total"] == 8
    ts = env.ev.trials(rid)
    assert len(ts) == 8 and all(t["final_score"] == 1.0 and t["category"] == "passed" and t["is_mock"] for t in ts)
    d = env.ev.trial(ts[0]["id"])
    assert d["usage"]["input_tokens"] > 0 and d["cost_usd"] == 0.0 and d["response_meta"]["simulated"] is True
    assert d["score"]["rubric"]["score"] == 1.0 and d["score"]["rubric"]["coverage"] == 0.7  # manual criterion is not deterministically scored
    assert d["score"]["execution"]["outcome"] == "passed" and "hidden model reasoning" in d["observability_note"].lower()
    assert [a["id"] for a in d["score"]["assertions"]] == ["format", "tests", "all_pass"]
    agg = env.ev.get(f"/runs/{rid}/summary").json()["models"][0]
    assert agg["mean_score"] == 1.0 and agg["pass_rate"] == 1.0 and agg["inconsistent_tasks"] == [] and agg["tokens"]["input"] > 0


def case_multi_model_comparison_and_failure_classification(env):
    models = [E, ("mock", "mock-average"), ("mock", "mock-sloppy"), ("mock", "mock-chatty"), ("mock", "mock-syntax"), ("mock", "mock-truncated"), ("mock", "mock-slowcode"), ("mock", "mock-oomcode")]
    _, rid = env.ev.start(models, trials=1)
    agg = {m["model"]: m for m in env.ev.get(f"/runs/{rid}/summary").json()["models"]}
    assert agg["mock-expert"]["mean_score"] == 1.0
    assert agg["mock-average"]["failure_distribution"].keys() <= {"passed", "assertion_failure"} and "assertion_failure" in agg["mock-average"]["failure_distribution"]
    assert 0 < agg["mock-average"]["mean_score"] < 1
    assert agg["mock-chatty"]["failure_distribution"] == {"invalid_format": 4} and agg["mock-truncated"]["failure_distribution"] == {"invalid_format": 4}
    assert agg["mock-syntax"]["failure_distribution"] == {"implementation_failure": 4}
    assert agg["mock-slowcode"]["failure_distribution"] == {"timeout": 4} and agg["mock-oomcode"]["failure_distribution"] == {"resource_limit": 4}
    assert agg["mock-sloppy"]["failure_distribution"].keys() <= {"implementation_failure", "instruction_following", "assertion_failure", "passed"}
    assert agg["mock-expert"]["mean_score"] > agg["mock-average"]["mean_score"] > agg["mock-chatty"]["mean_score"]
    t = env.ev.trials(rid, model_key="mock/mock-truncated#5")[0]
    assert "truncated" in json.dumps(env.ev.trial(t["id"])["classification"]["evidence"]) and env.ev.trial(t["id"])["exec_job_id"] is None  # nothing executed
    for ts in env.ev.trials(rid, category="timeout") + env.ev.trials(rid, category="resource_limit"):
        assert ts["final_score"] is not None and ts["final_score"] <= 0.1  # only the format assertion can score


def case_inconsistent_scores_across_trials_are_flagged(env):
    _, rid = env.ev.start([("mock", "mock-erratic")], trials=2)
    m = env.ev.get(f"/runs/{rid}/summary").json()["models"][0]
    assert m["inconsistent_tasks"] and m["score_stdev"] > 0 and all(m["tasks"][t]["inconsistent"] for t in m["inconsistent_tasks"])


def case_provider_outage_is_not_a_model_failure(env):
    _, rid = env.ev.start([("mock", "mock-outage"), E], trials=1)
    outage = env.ev.trials(rid, model_key="mock/mock-outage#0")
    assert {t["status"] for t in outage} == {"failed"} and {t["category"] for t in outage} == {"provider_error"} and all(t["final_score"] is None for t in outage)
    d = env.ev.trial(outage[0]["id"])
    assert len(d["response_meta"]["retry_events"]) == 4 and d["classification"]["evidence"][0]["attempts"] == 4  # bounded: 1 + 3 retries
    assert env.ev.get(f"/runs/{rid}").json()["status"] == "completed"
    m = {x["model"]: x for x in env.ev.get(f"/runs/{rid}/summary").json()["models"]}
    assert m["mock-outage"]["mean_score"] is None and m["mock-outage"]["n_provider_failures"] == 4 and m["mock-expert"]["mean_score"] == 1.0


def case_rate_limit_retried_then_succeeds_and_auth_not_retried(env):
    _, rid = env.ev.start([("mock", "mock-ratelimit"), ("mock", "mock-auth"), ("mock", "mock-timeout")], tasks=["fizzbuzz"])
    rl = env.ev.trial(env.ev.trials(rid, model_key="mock/mock-ratelimit#0")[0]["id"])
    assert rl["status"] == "completed" and rl["final_score"] == 1.0 and rl["response_meta"]["attempts"] == 3
    assert [e["kind"] for e in rl["response_meta"]["retry_events"]] == ["rate_limit", "rate_limit"]
    au = env.ev.trial(env.ev.trials(rid, model_key="mock/mock-auth#1")[0]["id"])
    assert au["classification"]["category"] == "provider_error" and au["classification"]["evidence"][0]["attempts"] == 1 and au["classification"]["evidence"][0]["kind"] == "auth"
    to = env.ev.trial(env.ev.trials(rid, model_key="mock/mock-timeout#2")[0]["id"])
    assert to["classification"]["category"] == "provider_error" and to["classification"]["evidence"][0]["kind"] == "timeout" and to["classification"]["evidence"][0]["attempts"] == 4


def case_missing_usage_is_reported_not_invented(env):
    _, rid = env.ev.start([("mock", "mock-nousage")], tasks=["fizzbuzz", "ports"])
    ts = env.ev.trials(rid)
    assert all(t["usage"] is None and t["cost_usd"] is None and t["final_score"] == 1.0 for t in ts)
    m = env.ev.get(f"/runs/{rid}/summary").json()["models"][0]
    assert m["tokens"]["trials_missing_usage"] == 2 and m["tokens"]["input"] == 0 and m["cost_usd"]["total"] is None


def case_duplicate_delivery_calls_provider_and_sandbox_once(env, monkeypatch):
    calls = []

    class Counting:
        id, label, billable, simulated = "mock", "count", False, True

        def __init__(self):
            from app.llm.mock import MockProvider
            self.inner = MockProvider()

        def configured(self): return True

        def complete(self, req):
            calls.append(req.trial_key)
            return self.inner.complete(req)
    from tests.eval_support import attach_eval
    attach_eval(env, monkeypatch, {"mock": Counting()})
    vid = env.upload(eb.eval_suite(), name="e.zip", auto_qc="false").json()["version"]["id"]
    r = env.ev.post("/runs", {"version_id": vid, "config": {"models": [{"provider": "mock", "model": "mock-expert"}], "trials": 1, "tasks": ["fizzbuzz", "ports"]}})
    assert r.status_code == 202
    first = list(env.ev.q.trial)
    env.ev.q.trial.extend(first * 3)  # every message delivered four times
    env.ev.drain()
    assert len(calls) == len(first) == 2 and len(env.exec.runner.calls) == 2
    rid = r.json()["id"]
    with env.Session() as db:
        assert {t.attempts for t in db.scalars(select(EvalTrial).where(EvalTrial.run_id == uuid.UUID(rid)))} == {1}
        assert db.query(ExecutionResult).filter(ExecutionResult.run_id == uuid.UUID(rid)).count() == 2
    assert env.ev.get(f"/runs/{rid}").json()["status"] == "completed"


def case_guards_untrusted_billable_and_auth(env):
    up = env.upload(b.valid_package(), name="p.zip", auto_qc="false").json()["version"]["id"]
    ok = {"models": [{"provider": "mock", "model": "mock-expert"}]}
    r = env.ev.post("/runs", {"version_id": up, "config": ok})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "EXECUTION_NOT_PERMITTED"  # generated code never runs for non-allow-listed packages
    vid = env.upload(eb.eval_suite(), name="e.zip", auto_qc="false").json()["version"]["id"]
    for approve in (False, True):  # billable provider: blocked even when approved, because the server switch is off (and unconfigured)
        r = env.ev.post("/runs", {"version_id": vid, "config": {"models": [{"provider": "openai", "model": "gpt-4o-mini"}]}, "approve_billable": approve})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "PROVIDER_NOT_PERMITTED"
    assert env.ev.post("/runs", {"version_id": vid, "config": ok}, token=None).status_code == 401
    assert env.ev.post("/runs", {"version_id": vid, "config": ok}, token="nope").status_code == 401
    with env.Session() as db:
        assert db.query(EvalTrial).count() == 0 and db.query(ExecutionResult).count() == 0


def case_billable_requires_server_switch_and_explicit_approval(env, monkeypatch):
    from pydantic import SecretStr
    from app.core.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "openai_api_key", SecretStr("sk-test-0123456789abcdef"))
    vid = env.upload(eb.eval_suite(), name="e.zip", auto_qc="false").json()["version"]["id"]
    cfg = {"models": [{"provider": "openai", "model": "gpt-4o-mini"}], "tasks": ["fizzbuzz"]}
    assert env.ev.post("/runs", {"version_id": vid, "config": cfg, "approve_billable": True}).status_code == 403  # switch off
    monkeypatch.setattr(s, "llm_billable_enabled", True)
    r = env.ev.post("/runs", {"version_id": vid, "config": cfg, "approve_billable": False})
    assert r.status_code == 403 and "not explicitly approved" in r.json()["detail"]["message"]
    assert env.ev.get("/providers").json()["providers"][3]["available"] is True
    env.ev.q.trial.clear()
    # approved + enabled passes the billable gate, but generated code from a non-mock provider is still never executed (Phase 5 restriction)
    r = env.ev.post("/runs", {"version_id": vid, "config": cfg, "approve_billable": True})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "EXECUTION_NOT_PERMITTED" and "not permitted" in r.json()["detail"]["message"]
    monkeypatch.setattr(s, "model_code_exec_providers", "mock,openai")  # explicit operator opt-in: created, but nothing is called here (no network)
    assert env.ev.post("/runs", {"version_id": vid, "config": cfg, "approve_billable": True}).status_code == 202
    env.ev.q.trial.clear()


def case_judge_is_subjective_and_never_changes_scores(env):
    _, base = env.ev.start([E], tasks=["fizzbuzz", "slugify"])
    _, judged = env.ev.start([E], tasks=["fizzbuzz", "slugify"], judge={"provider": "mock", "model": "mock-judge"})
    a, b2 = env.ev.trials(base), env.ev.trials(judged)
    assert [t["final_score"] for t in a] == [t["final_score"] for t in b2] == [1.0, 1.0]
    d = env.ev.trial(b2[0]["id"])
    assert d["judge"]["subjective"] is True and d["judge"]["status"] == "done" and 0 <= d["judge"]["score"] <= 1 and "MOCK" in d["judge"]["note"] and d["judge"]["criteria"][0]["id"] == "clarity"
    assert env.ev.trial(a[0]["id"])["judge"] is None
    m = env.ev.get(f"/runs/{judged}/summary").json()["models"][0]
    assert m["judge"]["subjective"] is True and m["mean_score"] == 1.0
    assert env.ev.get(f"/runs/{judged}").json()["status"] == "completed"


def case_prompt_and_config_versioning(env):
    p = {"name": "custom", "response_format": "fenced_code", "system": "FORMAT: fenced_code. Reply with one python block.", "template": "TASK_ID: {task_id}\n{instructions}\n"}
    v1 = env.ev.post("/prompts", p).json()
    assert v1["version"] == 1 and v1["created"] and env.ev.post("/prompts", p).json() == {**v1, "created": False}
    v2 = env.ev.post("/prompts", {**p, "system": p["system"] + " Be brief."}).json()
    assert v2["version"] == 2
    assert env.ev.post("/prompts", {**p, "template": "no placeholders"}).status_code == 422
    names = {(x["name"], x["version"]) for x in env.ev.get("/prompts").json()}
    assert {("code-solution", 1), ("code-solution", 2), ("custom", 1), ("custom", 2)} <= names
    cfg = {"models": [{"provider": "mock", "model": "mock-expert"}], "trials": 1, "tasks": ["fizzbuzz"]}
    c1 = env.ev.post("/configs", {"name": "smoke", "config": cfg}).json()
    assert c1["version"] == 1 and env.ev.post("/configs", {"name": "smoke", "config": cfg}).json()["id"] == c1["id"]
    c2 = env.ev.post("/configs", {"name": "smoke", "config": {**cfg, "trials": 2}}).json()
    assert c2["version"] == 2
    vid = env.upload(eb.eval_suite(), name="e.zip", auto_qc="false").json()["version"]["id"]
    r1 = env.ev.post("/runs", {"version_id": vid, "config_id": c1["id"]}).json()
    r2 = env.ev.post("/runs", {"version_id": vid, "config_id": c2["id"]}).json()
    env.ev.drain()
    assert r1["config"]["config_ref"]["version"] == 1 and r2["config"]["config_ref"]["version"] == 2 and r1["progress_total"] == 1 and r2["progress_total"] == 2
    # fenced-code prompt (v2) works end to end through a different parser
    _, rid = env.ev.start([E], tasks=["slugify"], prompt={"name": "code-solution", "version": 2})
    t = env.ev.trial(env.ev.trials(rid)[0]["id"])
    assert t["final_score"] == 1.0 and t["parse"]["format"] == "fenced_code" and t["request"]["prompt"] == "code-solution@v2"
    old = env.ev.get(f"/runs/{rid}").json()["config"]["prompt"]
    assert old["version"] == 2 and old["hash"]


def case_credentials_never_leak(env, monkeypatch):
    from pydantic import SecretStr
    from app.core.config import get_settings
    from tests.eval_support import attach_eval
    key = "sk-live-ABCDEF0123456789abcdef"
    monkeypatch.setattr(get_settings(), "openai_api_key", SecretStr(key))

    class Leaky:
        id, label, billable, simulated = "mock", "leaky", False, True

        def configured(self): return True

        def complete(self, req):
            if req.trial_key.startswith("ports"):
                raise ProviderError("auth", f"HTTP 401: invalid key {key} Authorization: Bearer {key}", 401)
            return LLMResponse(text=json.dumps({"files": {"solution.py": "def fizzbuzz(n):\n    return []\n"}, "notes": f"my key is {key}"}), provider="mock", model=req.model, latency_ms=5,
                               usage=Usage(1, 1), simulated=True)
    attach_eval(env, monkeypatch, {"mock": Leaky()})
    _, rid = env.ev.start([("mock", "mock-expert")], tasks=["fizzbuzz", "ports"])
    blobs = [env.ev.get(f"/runs/{rid}/report?download=true").text, env.ev.get(f"/runs/{rid}").text, env.ev.get(f"/runs/{rid}/summary").text, env.ev.get("/providers").text, env.ev.get("/configs").text]
    for t in env.ev.trials(rid):
        blobs.append(json.dumps(env.ev.trial(t["id"])))
    with env.Session() as db:
        for t in db.scalars(select(EvalTrial).where(EvalTrial.run_id == uuid.UUID(rid))):  # also not stored in the database
            blobs.append(json.dumps([t.error, t.response_text, t.response_meta, t.classification, t.score, t.request]))
    assert not any(key in x or "ABCDEF0123456789" in x for x in blobs)
    assert any("[REDACTED]" in x for x in blobs)


def case_report_compare_and_filters(env):
    _, rid = env.ev.start([E, ("mock", "mock-average")], trials=1)
    rep = env.ev.get(f"/runs/{rid}/report?download=true")
    doc = rep.json()
    assert "attachment" in rep.headers["content-disposition"] and doc["schema"] == "evalforge.evaluation-report/1" and doc["contains_mock_results"] is True
    assert len(doc["trials"]) == 8 and any("MOCK" in c for c in doc["caveats"]) and any("hidden" in c.lower() for c in doc["caveats"]) and doc["aggregate"]["models"]
    assert len(env.ev.trials(rid, task="fizzbuzz")) == 2 and len(env.ev.trials(rid, category="passed")) >= 4 and env.ev.trials(rid, q="zzzznotthere") == []
    a, bb = env.ev.trials(rid, model_key="mock/mock-expert#0", task="fizzbuzz")[0], env.ev.trials(rid, model_key="mock/mock-average#1", task="fizzbuzz")[0]
    cmp = env.ev.get(f"/trials/{a['id']}/compare/{bb['id']}").json()
    assert cmp["same_task"] is True and cmp["a"]["id"] == a["id"] and "score_delta" in cmp and isinstance(cmp["response_diff"], list)


def case_cancel_marks_pending_trials(env):
    vid = env.upload(eb.eval_suite(), name="e.zip", auto_qc="false").json()["version"]["id"]
    rid = env.ev.post("/runs", {"version_id": vid, "config": {"models": [{"provider": "mock", "model": "mock-expert"}], "trials": 1}}).json()["id"]
    assert env.ev.post(f"/runs/{rid}/cancel").status_code == 200
    env.ev.drain()
    run = env.ev.get(f"/runs/{rid}").json()
    assert run["status"] == "cancelled" and run["trial_counts"] == {"cancelled": 4} and not env.exec.runner.calls
    assert env.ev.post(f"/runs/{rid}/cancel").status_code == 409


def case_invalid_configs_are_rejected(env):
    vid = env.upload(eb.eval_suite(), name="e.zip", auto_qc="false").json()["version"]["id"]
    bad = [{}, {"models": []}, {"models": [{"provider": "nope", "model": "x"}]}, {"models": [{"provider": "mock", "model": "mock-expert", "params": {"temperature": 9}}]},
           {"models": [{"provider": "mock", "model": "mock-expert"}], "trials": 0}, {"models": [{"provider": "mock", "model": "mock-expert"}], "assertions": [{"type": "nope"}]},
           {"models": [{"provider": "mock", "model": "mock-expert"}], "tasks": ["missing-task"]}, {"models": [{"provider": "mock", "model": "mock-expert"}], "timeout_s": 1},
           {"models": [{"provider": "mock", "model": "mock-expert"}] * 2}, {"models": [{"provider": "mock", "model": "mock-expert"}], "prompt": {"name": "ghost", "version": 9}}]
    for cfg in bad:
        r = env.ev.post("/runs", {"version_id": vid, "config": cfg})
        assert r.status_code == 422 and r.json()["detail"]["errors"], cfg
    with env.Session() as db:
        assert db.query(EvalTrial).count() == 0


def case_custom_assertions_are_scored_deterministically(env):
    _, rid = env.ev.start([E, ("mock", "mock-average")], tasks=["fizzbuzz", "ports"], assertions=[
        {"id": "tests", "type": "tests_pass_ratio", "weight": 2}, {"id": "short", "type": "max_code_chars", "value": 10, "weight": 1}, {"id": "def", "type": "defines_symbol", "name": "fizzbuzz", "weight": 1}])
    t = env.ev.trial(env.ev.trials(rid, model_key="mock/mock-expert#0", task="fizzbuzz")[0]["id"])
    assert {a["id"]: a["score"] for a in t["score"]["assertions"]} == {"tests": 1.0, "short": 0.0, "def": 1.0} and t["final_score"] == 0.75
