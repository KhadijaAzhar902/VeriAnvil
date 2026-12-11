from types import SimpleNamespace

import pytest

from app.intel import gates, regression as reg
from app.intel.versions import diff_findings, diff_rubric, diff_tasks
from app.qc.engine import FindingDraft
from tests.intel_support import REAL, dataset, series, trial

K = "m#0"


def cmp(b, c, **th):
    return reg.compare_datasets(dataset(b), dataset(c), th or None)


def row(res, task="t"):
    return next(r for p in res["pairs"] for r in p["tasks"] if r["task"] == task)


# ---- threshold boundaries ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("base,cand,expect", [
    ([0.8, 0.8], [0.7, 0.7], "regression"),        # drop of exactly 0.10 is a regression (inclusive boundary)
    ([0.8, 0.8], [0.71, 0.71], "stable"),
    ([0.8, 0.8], [0.9, 0.9], "improvement"),       # +0.10 exactly
    ([0.8, 0.8], [0.8, 0.8], "stable"),
    ([1.0, 1.0], [0.0, 0.0], "regression"),
])
def test_score_threshold_boundary(base, cand, expect):
    assert row(cmp(series("t", K, base), series("t", K, cand)))["status"] == expect


def test_custom_threshold_and_validation():
    assert row(cmp(series("t", K, [0.8, 0.8]), series("t", K, [0.75, 0.75]), score_drop=0.05))["status"] == "regression"
    for bad in ({"nope": 1}, {"score_drop": -1}, {"score_drop": "x"}, {"min_samples": 0}, {"score_drop": True}):
        with pytest.raises(reg.RegressionError):
            reg.normalize_thresholds(bad)


def test_min_samples_boundary():
    one = cmp(series("t", K, [1.0]), series("t", K, [0.0]))
    assert row(one)["status"] == "insufficient_samples" and one["verdict"] == "inconclusive"  # one trial per side is never enough by default
    two = cmp(series("t", K, [1.0, 1.0]), series("t", K, [0.0, 0.0]))
    assert row(two)["status"] == "regression" and two["verdict"] == "regression"
    assert row(cmp(series("t", K, [1.0]), series("t", K, [0.0]), min_samples=1))["status"] == "regression"


# ---- missing / inconclusive data is never a zero and never a pass -----------------------------------------------------
def test_provider_errors_are_excluded_not_zero():
    base = series("t", K, [1.0, 1.0, 1.0])
    cand = series("t", K, [1.0, 1.0]) + [trial("t", K, 2, 0.0, "provider_error")]
    r = row(cmp(base, cand))
    assert r["status"] == "stable" and r["candidate"]["mean"] == 1.0 and r["candidate"]["n_excluded"] == 1 and r["candidate"]["excluded_by_category"] == {"provider_error": 1}


def test_all_excluded_is_insufficient_not_a_regression_or_pass():
    base = series("t", K, [1.0, 1.0])
    cand = [trial("t", K, i, 0.0, "infrastructure_error") for i in range(3)]
    res = cmp(base, cand)
    r = row(res)
    assert r["status"] == "insufficient_samples" and "excluded" in r["reason"] and res["verdict"] == "inconclusive" and res["summary"]["regressions"] == 0


@pytest.mark.parametrize("cat", ["inconclusive", "benchmark_defect", "infrastructure_error", "provider_error"])
def test_unreliable_categories_never_count(cat):
    r = row(cmp(series("t", K, [0.5, 0.5]), series("t", K, [0.5, 0.5]) + [trial("t", K, 9, 1.0, cat)]))
    assert r["candidate"]["n_scored"] == 2 and r["candidate"]["mean"] == 0.5


def test_unfinished_trials_are_missing_not_scored():
    cand = series("t", K, [1.0, 1.0]) + [trial("t", K, 2, None, None, status="queued"), trial("t", K, 3, None, None, status="cancelled")]
    r = row(cmp(series("t", K, [1.0, 1.0]), cand))
    assert r["candidate"]["n_missing"] == 2 and r["candidate"]["n_scored"] == 2 and r["status"] == "stable"


def test_pass_rate_only_counts_scored_trials():
    base = series("t", K, [1.0, 1.0, 1.0, 1.0])
    cand = series("t", K, [1.0, 1.0], category="passed") + [trial("t", K, i, 0.0, "inconclusive") for i in (2, 3)]
    res = cmp(base, cand)
    m = {x["metric"]: x for x in res["pairs"][0]["metrics"]}
    assert m["pass_rate"]["candidate"] == 1.0  # inconclusive trials are not "successes" and not "failures": excluded


# ---- compatibility ------------------------------------------------------------------------------------------------------
def test_different_benchmarks_and_assertions_are_incomparable():
    t = series("t", K, [1.0, 1.0])
    a = reg.compare_datasets(dataset(t, bench="b1"), dataset(t, bench="b2"))
    assert a["verdict"] == "incomparable" and a["pairs"] == [] and "different benchmarks" in a["reason"]
    b = reg.compare_datasets(dataset(t, assertions="x"), dataset(t, assertions="y"))
    assert b["verdict"] == "incomparable" and "scoring assertions" in b["reason"]
    c = reg.compare_datasets(dataset(t, status="running"), dataset(t))
    assert c["verdict"] == "incomparable"


def test_prompt_and_version_differences_are_reported():
    t = series("t", K, [1.0, 1.0])
    r = reg.compare_datasets(dataset(t, prompt="p1", sha="a"), dataset(t, prompt="p2", sha="b"))
    assert set(r["compatibility"]["differs"]) == {"prompt", "benchmark_version"} and r["compatibility"]["comparable"]


def test_changed_task_definition_is_excluded():
    base = dataset(series("t", K, [1.0, 1.0]) + series("u", K, [1.0, 1.0]), hashes={"t": "1", "u": "1"})
    cand = dataset(series("t", K, [0.0, 0.0]) + series("u", K, [1.0, 1.0]), hashes={"t": "2", "u": "1"})
    res = reg.compare_datasets(base, cand)
    assert row(res, "t")["status"] == "incomparable" and row(res, "u")["status"] == "stable" and res["summary"]["regressions"] == 0


def test_mock_vs_real_pair_is_incomparable():
    t = series("t", K, [1.0, 1.0])
    auto = reg.compare_datasets(dataset(t), dataset(t, REAL))
    assert auto["pairs"] == [] and auto["unmatched_candidate"] == [K]  # a mock model is never auto-matched with a real one
    res = reg.compare_datasets(dataset(t), dataset(t, REAL), pairs=[{"base": K, "candidate": K}])  # ...and an explicit pairing is still refused
    assert res["pairs"][0]["comparable"] is False and "mock" in res["pairs"][0]["reason"]


def test_task_present_on_one_side_only():
    res = cmp(series("t", K, [1.0, 1.0]) + series("only_base", K, [1.0, 1.0]), series("t", K, [1.0, 1.0]) + series("only_cand", K, [1.0, 1.0]))
    assert row(res, "only_base")["status"] == "missing_in_candidate" and row(res, "only_cand")["status"] == "missing_in_base"


def test_model_matching_modes_and_unmatched():
    bm = {"a#0": {"provider": "p", "model": "x", "params": {"t": 0}, "is_mock": True}, "b#1": {"provider": "p", "model": "y", "params": {"t": 0}, "is_mock": True}}
    cm = {"c#0": {"provider": "p", "model": "x", "params": {"t": 0}, "is_mock": True}, "d#1": {"provider": "p", "model": "y", "params": {"t": 1}, "is_mock": True},
          "e#2": {"provider": "p", "model": "z", "params": {}, "is_mock": True}}
    mm = reg.match_models({"models": bm}, {"models": cm})
    assert {(b, c, h) for b, c, h in mm["pairs"]} == {("a#0", "c#0", "identical"), ("b#1", "d#1", "same model, different parameters")}
    assert mm["unmatched_candidate"] == ["e#2"] and mm["unmatched_base"] == []
    exp = reg.match_models({"models": bm}, {"models": cm}, [{"base": "a#0", "candidate": "e#2"}])
    assert exp["pairs"] == [("a#0", "e#2", "explicit")]
    with pytest.raises(reg.RegressionError):
        reg.match_models({"models": bm}, {"models": cm}, [{"base": "nope", "candidate": "e#2"}])


# ---- consistency ----------------------------------------------------------------------------------------------------------
def test_repeated_trial_consistency_flags():
    r = row(cmp(series("t", K, [1.0, 0.2, 1.0]), series("t", K, [0.1, 0.1, 0.1])))
    assert r["inconsistent"] is True and r["confidence"] == "low" and r["status"] == "regression"
    steady = row(cmp(series("t", K, [0.9, 0.9, 0.9]), series("t", K, [0.5, 0.5, 0.5])))
    assert steady["inconsistent"] is False and steady["confidence"] == "high"
    noisy = row(cmp(series("t", K, [1.0, 0.5, 1.0]), series("t", K, [0.8, 0.75, 0.8])))  # delta 0.15 smaller than the observed range 0.5
    assert noisy["within_noise"] is True


# ---- metrics ---------------------------------------------------------------------------------------------------------------
def metric(res, name):
    return next(m for m in res["pairs"][0]["metrics"] if m["metric"] == name)


def test_latency_threshold_boundary_and_zero_baseline():
    s = lambda lat: series("t", K, [1.0, 1.0], lat=lat)  # noqa: E731
    assert metric(cmp(s(100), s(150)), "latency_p50_ms")["breach"] is True          # +50% exactly
    assert metric(cmp(s(100), s(149)), "latency_p50_ms")["breach"] is False
    z = metric(cmp(s(0), s(10)), "latency_p50_ms")
    assert z["status"] == "unavailable" and z["breach"] is None


def test_missing_usage_and_cost_are_unavailable_not_zero():
    nou = lambda: series("t", K, [1.0, 1.0], tin=None, tout=None)  # noqa: E731
    r = cmp(series("t", K, [1.0, 1.0]), nou())
    tok = metric(r, "tokens_per_trial")
    assert tok["status"] == "unavailable" and tok["candidate"] is None and "usage" in tok["reason"]
    c = metric(r, "cost_per_trial_usd")
    assert c["status"] == "unavailable" and "simulated" in c["reason"]
    real_b, real_c = dataset(series("t", K, [1.0, 1.0], cost=0.01), REAL), dataset(series("t", K, [1.0, 1.0], cost=0.02), REAL)
    rc = metric(reg.compare_datasets(real_b, real_c), "cost_per_trial_usd")
    assert rc["breach"] is True and rc["pct_change"] == 100.0


def test_metric_breach_makes_verdict_regression_even_if_scores_stable():
    res = cmp(series("t", K, [1.0, 1.0], lat=100), series("t", K, [1.0, 1.0], lat=400))
    assert res["summary"]["regressions"] == 0 and "latency_p50_ms" in res["pairs"][0]["summary"]["metric_breaches"] and res["verdict"] == "regression"


def test_no_regression_verdict():
    assert cmp(series("t", K, [1.0, 1.0]), series("t", K, [1.0, 1.0]))["verdict"] == "no_regression"


def test_regression_is_deterministic():
    a = cmp(series("t", K, [1.0, 0.5, 0.75]), series("t", K, [0.4, 0.5, 0.6]))
    b = cmp(series("t", K, [1.0, 0.5, 0.75]), series("t", K, [0.4, 0.5, 0.6]))
    assert a == b


# ---- fingerprints and finding diff -------------------------------------------------------------------------------------------
def draft(**kw):
    base = dict(rule_id="EF-X", category="c", severity="high", confidence="confirmed", title="t", message="m", remediation="r", file="a.py", task="t1", key="k")
    base.update(kw)
    return FindingDraft(**base)


def test_fingerprint_stable_and_sensitive():
    assert draft().fingerprint == draft(message="different wording", severity="low", remediation="x", evidence={"a": 1}).fingerprint  # key evidence decides, not prose or severity
    assert draft().fingerprint != draft(file="b.py").fingerprint
    assert draft().fingerprint != draft(task="t2").fingerprint
    assert draft().fingerprint != draft(rule_id="EF-Y").fingerprint
    assert draft().fingerprint != draft(key="k2").fingerprint


def f(fp, sev="high", rule="R1", task="t"):
    return {"fingerprint": fp, "rule_id": rule, "severity": sev, "task": task, "file": None}


def test_diff_findings_categories():
    base = {k: f(k, s) for k, s in (("a", "high"), ("b", "low"), ("c", "critical"))}
    cand = {k: f(k, s) for k, s in (("a", "high"), ("b", "high"), ("d", "medium"))}
    d = diff_findings(base, cand)
    assert [x["fingerprint"] for x in d["new"]] == ["d"] and [x["fingerprint"] for x in d["resolved"]] == ["c"]
    assert [x["fingerprint"] for x in d["unchanged"]] == ["a"]
    ch = d["severity_changed"]
    assert len(ch) == 1 and ch[0]["from_severity"] == "low" and ch[0]["to_severity"] == "high" and ch[0]["direction"] == "escalated"
    assert diff_findings(cand, base)["severity_changed"][0]["direction"] == "reduced"
    assert diff_findings({}, {}) == {"new": [], "resolved": [], "unchanged": [], "severity_changed": []}


def test_task_and_rubric_diff():
    t = lambda i="i", s="s", crit=None: {"title": "x", "instructions_hash": i, "spec_hash": s, "criteria": crit or {}, "environment": {}}  # noqa: E731
    d = diff_tasks({"a": t(), "b": t(), "c": t(i="1")}, {"a": t(), "c": t(i="2"), "d": t()})
    assert d["added"] == ["d"] and d["removed"] == ["b"] and d["changed"][0]["task"] == "c" and d["changed"][0]["changed"] == ["instructions"] and d["unchanged"] == ["a"]
    rub = diff_rubric({"x": {"weight": .5, "description": "d", "kind": "automated"}, "y": {"weight": .5, "description": "d", "kind": "manual"}},
                      {"x": {"weight": .7, "description": "d", "kind": "automated"}, "z": {"weight": .3, "description": "d", "kind": "manual"}})
    assert {(r["criterion"], r["change"]) for r in rub} == {("x", "weight"), ("y", "removed"), ("z", "added")}


# ---- quality gates -----------------------------------------------------------------------------------------------------------
def ctx(trials=None, *, models=None, qc="GO", findings=(), runtime="PASS", baseline=None, mock=True):
    ds = dataset(trials, models) if trials is not None else None
    return {"qc": SimpleNamespace(verdict=qc) if qc else None, "findings": list(findings), "runtime": SimpleNamespace(verdict=runtime, id="rt") if runtime else None,
            "dataset": ds, "baseline": baseline}


def status(res, cid):
    return next(c["status"] for c in res["checks"] if c["id"] == cid)


def test_policy_validation_errors():
    for bad, frag in [({}, "non-empty"), ({"bogus": {"a": 1}}, "unknown section"), ({"evaluation": {"min_mean_score": 2}}, "[0, 1]"), ({"evaluation": {"x": 1}}, "unknown setting"),
                      ({"static": {"max_critical_findings": -1}}, "invalid"), ({"static": {"allowed_verdicts": ["MAYBE"]}}, "subset"), ({"evaluation": {}}, "non-empty"),
                      ({"regression": {"thresholds": {"zzz": 1}}}, "thresholds")]:
        with pytest.raises(gates.PolicyError) as e:
            gates.normalize_policy(bad)
        assert frag in str(e.value), (bad, str(e.value))
    assert gates.normalize_policy(gates.BUILTIN["config"])


def test_min_score_boundary():
    tr = series("t", K, [0.8, 0.8, 0.8, 0.8])
    assert status(gates.evaluate(ctx(tr), {"evaluation": {"min_mean_score": 0.8}}), "evaluation.min_mean_score") == "PASS"  # equal passes
    assert status(gates.evaluate(ctx(tr), {"evaluation": {"min_mean_score": 0.81}}), "evaluation.min_mean_score") == "FAIL"


def test_failure_rate_and_provider_error_rate():
    tr = series("t", K, [1, 1, 0, 0]) [:2] + [trial("t", K, 2, 0.2, "assertion_failure"), trial("t", K, 3, 0.2, "assertion_failure")]
    assert status(gates.evaluate(ctx(tr), {"evaluation": {"max_failure_rate": 0.5}}), "evaluation.max_failure_rate") == "PASS"  # exactly 50%
    assert status(gates.evaluate(ctx(tr), {"evaluation": {"max_failure_rate": 0.49}}), "evaluation.max_failure_rate") == "FAIL"
    pe = series("t", K, [1.0, 1.0]) + [trial("t", K, 2, None, "provider_error"), trial("t", K, 3, None, "provider_error")]
    r = gates.evaluate(ctx(pe), {"evaluation": {"max_provider_error_rate": 0.4}})
    assert status(r, "evaluation.max_provider_error_rate") == "FAIL"


def test_missing_evidence_is_inconclusive_never_pass():
    r = gates.evaluate(ctx(None, qc=None, runtime=None), {"static": {"max_critical_findings": 0}, "runtime": {"required": True}, "evaluation": {"min_mean_score": 0.1}})
    assert r["decision"] == "INCONCLUSIVE" and {c["status"] for c in r["checks"]} == {"INCONCLUSIVE"}
    few = gates.evaluate(ctx(series("t", K, [1.0])), {"evaluation": {"min_mean_score": 0.5, "min_scored_trials": 3}})
    assert few["decision"] == "INCONCLUSIVE"
    allexcl = gates.evaluate(ctx([trial("t", K, i, 0.0, "provider_error") for i in range(4)]), {"evaluation": {"min_mean_score": 0.1}})
    assert status(allexcl, "evaluation.min_mean_score") == "INCONCLUSIVE"


def test_static_runtime_checks():
    crit = [{"rule_id": "EF-1", "severity": "critical", "task": "t", "file": None, "fingerprint": "x"}]
    r = gates.evaluate(ctx(None, findings=crit, runtime="FAIL"), {"static": {"max_critical_findings": 0, "allowed_verdicts": ["GO"]}, "runtime": {"required": True}})
    assert r["decision"] == "FAIL" and status(r, "static.max_critical_findings") == "FAIL" and status(r, "runtime.required") == "FAIL"
    assert status(gates.evaluate(ctx(None, findings=crit), {"static": {"max_critical_findings": 1}}), "static.max_critical_findings") == "PASS"
    assert status(gates.evaluate(ctx(None, runtime="INCONCLUSIVE"), {"runtime": {"required": True}}), "runtime.required") == "INCONCLUSIVE"
    assert status(gates.evaluate(ctx(None, qc="NO-GO"), {"static": {"allowed_verdicts": ["GO", "REVIEW"]}}), "static.allowed_verdicts") == "FAIL"
    assert gates.evaluate(ctx(None, runtime=None), {"runtime": {"required": False}})["decision"] == "INCONCLUSIVE"  # nothing left to check => not a pass


def test_decision_precedence_fail_over_inconclusive_over_pass():
    tr = series("t", K, [1.0] * 4)
    pol = {"evaluation": {"min_mean_score": 0.5, "max_cost_per_trial_usd": 1.0}}
    r = gates.evaluate(ctx(tr), pol)
    assert status(r, "evaluation.min_mean_score") == "PASS" and status(r, "evaluation.max_cost_per_trial_usd") == "INCONCLUSIVE" and r["decision"] == "INCONCLUSIVE"  # mock => cost n/a
    r2 = gates.evaluate(ctx(tr, qc="NO-GO"), {**pol, "static": {"allowed_verdicts": ["GO"]}})
    assert r2["decision"] == "FAIL"
    ok = gates.evaluate(ctx(tr), {"evaluation": {"min_mean_score": 0.5}})
    assert ok["decision"] == "PASS" and ok["counts"] == {"PASS": 1, "FAIL": 0, "INCONCLUSIVE": 0}


def test_latency_and_cost_thresholds_with_real_models():
    tr = series("t", K, [1.0] * 4, lat=500, cost=0.02)
    pol = {"evaluation": {"max_latency_p95_ms": 500, "max_cost_per_trial_usd": 0.02}}
    d = dataset(tr, REAL)
    c = {"qc": None, "findings": [], "runtime": None, "dataset": d, "baseline": None}
    assert gates.evaluate(c, pol)["decision"] == "PASS"  # equality is within limit
    tr2 = series("t", K, [1.0] * 4, lat=501, cost=0.021)
    r = gates.evaluate({**c, "dataset": dataset(tr2, REAL)}, pol)
    assert status(r, "evaluation.max_latency_p95_ms") == "FAIL" and status(r, "evaluation.max_cost_per_trial_usd") == "FAIL"


def test_regression_gate_degradation_boundary_and_missing_baseline():
    base = dataset(series("t", K, [0.8, 0.8, 0.8]))
    pol = {"regression": {"max_score_degradation": 0.05, "max_regressed_tasks": 0}}
    cur = lambda s: {"qc": None, "findings": [], "runtime": None, "dataset": dataset(series("t", K, [s] * 3)), "baseline": base}  # noqa: E731
    assert status(gates.evaluate(cur(0.75), pol), "regression.max_score_degradation") == "PASS"   # drop exactly 0.05 allowed
    r = gates.evaluate(cur(0.74), pol)
    assert status(r, "regression.max_score_degradation") == "FAIL" and r["decision"] == "FAIL"
    nb = {**cur(0.8), "baseline": None}
    assert gates.evaluate(nb, pol)["decision"] == "INCONCLUSIVE"
    inc = {**cur(0.8), "dataset": dataset(series("t", K, [0.8] * 3), assertions="other")}
    ri = gates.evaluate(inc, pol)
    assert ri["decision"] == "INCONCLUSIVE" and "incomparable" in ri["checks"][0]["message"]


def test_concurrent_pure_comparisons_are_isolated():
    from concurrent.futures import ThreadPoolExecutor
    b, c = series("t", K, [1.0, 0.5, 0.75]), series("t", K, [0.4, 0.5, 0.6])
    expected = cmp(b, c)
    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(lambda _: cmp(b, c), range(64)))
    assert all(r == expected for r in results)
