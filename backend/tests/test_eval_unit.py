import pytest

from app.evaluation import aggregate as agg, classify as cls, extract, scoring
from app.evaluation.limiter import LocalLimiter

PASSED = lambda *n: [{"nodeid": f"t.py::{x}", "outcome": "passed"} for x in n]  # noqa: E731
FAILED = lambda *n, msg="AssertionError: assert 1 == 2": [{"nodeid": f"t.py::{x}", "outcome": "failed", "message": msg} for x in n]  # noqa: E731


# ---- structured response validation ----------------------------------------------------------------------------------
GOOD = '{"files": {"solution.py": "def f():\\n    return 1\\n"}, "notes": "n"}'


@pytest.mark.parametrize("text,ok,frag,lenient", [
    (GOOD, True, "", False),
    ("Here you go:\n```json\n" + GOOD + "\n```", True, "", True),
    ('{"files": {"solution.py": "x"}, "extra": 1}', True, "unexpected top-level", True),
    ("", False, "empty", False), ("   ", False, "empty", False), ("I would loop over the list", False, "not valid JSON", False),
    (GOOD[:30], False, "truncated", False), ('{"files": []}', False, '"files" object', False), ('[1,2]', False, '"files" object', False),
    ('{"files": {"other.py": "x"}}', False, "exactly 'solution.py'", False), ('{"files": {"solution.py": ""}}', False, "non-empty", False),
    ('{"files": {"solution.py": 5}}', False, "non-empty", False), ('{"files": {"solution.py": "' + "x" * 60000 + '"}}', False, "exceeds", False),
])
def test_json_files_parsing(text, ok, frag, lenient):
    r = extract.parse_response(text, "json_files")
    assert r.ok is ok and (frag in " ".join(r.errors) or not frag) and r.lenient is lenient
    assert (r.code is not None) == ok


def test_fenced_parsing():
    assert extract.parse_response("x\n```python\nprint(1)\n```\n", "fenced_code").code == "print(1)\n"
    assert "no fenced" in extract.parse_response("print(1)", "fenced_code").errors[0]
    assert "exactly one" in extract.parse_response("```python\na\n```\n```python\nb\n```", "fenced_code").errors[0]
    assert "empty" in extract.parse_response("```python\n\n```", "fenced_code").errors[0]


# ---- deterministic scoring --------------------------------------------------------------------------------------------
def sc(assertions=None, **kw):
    base = dict(parse_ok=True, response_text="r", code="def f(): pass", tests=PASSED("a", "b"), executed=True)
    return scoring.score_assertions(assertions or scoring.DEFAULT_ASSERTIONS, **{**base, **kw})


def test_default_scoring_cases():
    assert sc()["score"] == 1.0
    assert sc(tests=PASSED("a") + FAILED("b"))["score"] == round(0.1 + 0.7 * 0.5, 4)  # format ok, half the tests, not all
    assert sc(parse_ok=False, code=None, tests=[], executed=False)["score"] == 0.0
    assert sc(tests=[{"nodeid": "x", "outcome": "skipped"}])["score"] == 0.1  # skipped tests are not evidence of passing
    assert sc() == sc()  # deterministic


def test_each_assertion_type_and_weighting():
    a = [{"id": "c", "type": "max_code_chars", "value": 5, "weight": 1}, {"id": "p", "type": "response_contains", "value": "foo", "weight": 1}, {"id": "n", "type": "response_not_contains", "value": "bar", "weight": 2},
         {"id": "d", "type": "defines_symbol", "name": "f", "weight": 4}]
    r = sc(a, response_text="foo", code="def f(): pass")
    assert {x["id"]: x["score"] for x in r["assertions"]} == {"c": 0.0, "p": 1.0, "n": 1.0, "d": 1.0} and r["score"] == round(7 / 8, 4)
    assert sc(a, code=None)["score"] < 1


@pytest.mark.parametrize("bad", [[], None, [{"type": "nope"}], [{"type": "tests_pass_ratio", "weight": 0}], [{"type": "tests_pass_ratio", "weight": float("nan")}], [{"type": "max_code_chars"}],
                                  [{"type": "tests_pass_ratio"}, {"type": "tests_pass_ratio"}], [{"type": "defines_symbol", "name": ""}], "x"])
def test_assertion_validation_rejects(bad):
    assert scoring.validate_assertions(bad)


def test_rubric_scoring_separates_automated_from_manual():
    crit = [{"id": "a", "weight": 0.5, "kind": "automated", "verifier_ref": "tasks/x/tests/t.py"}, {"id": "b", "weight": 0.3, "kind": "automated", "verifier_ref": "tasks/x/tests/other.py"},
            {"id": "m", "weight": 0.2, "kind": "manual"}]
    tests = [{"nodeid": "tasks/x/tests/t.py::1", "outcome": "passed"}, {"nodeid": "tasks/x/tests/t.py::2", "outcome": "failed"}]
    r = scoring.score_rubric(crit, tests, True)
    by = {c["id"]: c for c in r["criteria"]}
    assert by["a"]["score"] == 0.5 and by["b"]["score"] is None and by["m"]["score"] is None and r["score"] == 0.5 and r["coverage"] == 0.5
    n = scoring.score_rubric(crit, [], False)  # not executed: automated criteria count as zero, manual stays unscored
    assert n["score"] == 0.0 and n["coverage"] == 0.8


# ---- failure classification ---------------------------------------------------------------------------------------------
def C(execution=None, parse=None, provider_error=None, oracle=None, ident=False):
    return cls.classify(provider_error=provider_error, parse=parse if parse is not None else {"ok": True}, execution=execution, oracle=oracle, identical_to_reference=ident)


def X(outcome, tests=(), **summary):
    return {"outcome": outcome, "tests": list(tests), "summary": summary, "error": None}


PASS_OK = {"verdict": "PASS", "rules": []}


@pytest.mark.parametrize("kwargs,cat,minc,maxc", [
    (dict(provider_error={"kind": "server", "attempts": 4, "message": "x"}), "provider_error", .9, 1),
    (dict(parse={"ok": False, "errors": ["empty response"]}), "invalid_format", .9, 1),
    (dict(execution=None), "inconclusive", 0, .6),
    (dict(execution=X("infra_error")), "infrastructure_error", .8, 1),
    (dict(execution=X("harness_error")), "infrastructure_error", .8, 1),
    (dict(execution=X("timeout")), "timeout", .8, 1),
    (dict(execution=X("oom")), "resource_limit", .8, 1),
    (dict(execution=X("passed", PASSED("a")), oracle=PASS_OK), "passed", .85, 1),
    (dict(execution=X("passed", PASSED("a")), oracle=None), "passed", .5, .7),
    (dict(execution=X("passed", PASSED("a")), oracle={"verdict": "FAIL", "rules": ["EF-RUN-006"]}), "passed", 0, .4),
    (dict(execution=X("tests_failed", FAILED("a") + PASSED("b")), oracle=PASS_OK), "assertion_failure", .85, 1),
    (dict(execution=X("tests_failed", FAILED("a", "b", msg="TypeError: bad") + PASSED("c")), oracle=PASS_OK), "implementation_failure", .7, .9),
    (dict(execution=X("tests_failed", FAILED("a")), oracle=None), "assertion_failure", .5, .7),
    (dict(execution=X("tests_failed", FAILED("a")), ident=True), "benchmark_defect", .9, 1),
    (dict(execution=X("tests_failed", FAILED("a")), oracle={"verdict": "FAIL", "rules": ["EF-RUN-001"]}), "benchmark_defect", .5, .7),
    (dict(execution=X("verifier_error", collection_errors=[{"message": "SyntaxError: bad"}])), "implementation_failure", .85, 1),
    (dict(execution=X("verifier_error", collection_errors=[{"message": "ImportError: cannot import name 'f' from 'solution'"}])), "instruction_following", .7, .9),
    (dict(execution=X("verifier_error", collection_errors=[{"message": "ModuleNotFoundError: No module named 'numpy'"}])), "instruction_following", .6, .8),
    (dict(execution=X("verifier_error", collection_errors=[{"message": "", "detail": "E     SyntaxError: '(' was never closed"}])), "implementation_failure", .85, 1),  # real pytest puts the text in `detail`
    (dict(execution=X("verifier_error", collection_errors=[{"message": "", "detail": "ImportError while importing test module\nE   ImportError: cannot import name 'f'"}])), "instruction_following", .7, .9),
    (dict(execution=X("verifier_error", collection_errors=[{"message": "weird"}])), "inconclusive", 0, .6),
    (dict(execution=X("no_tests")), "inconclusive", 0, .6),
    (dict(execution=X("verifier_error", collection_errors=[{"message": "x"}]), oracle={"verdict": "FAIL", "rules": ["EF-RUN-004"]}), "benchmark_defect", .5, .7),
])
def test_classification_matrix(kwargs, cat, minc, maxc):
    r = C(**kwargs)
    assert r["category"] == cat and minc <= r["confidence"] <= maxc and r["evidence"] and r["summary"] and r["label"]


def test_classification_never_claims_reasoning_and_is_evidence_backed():
    for r in (C(execution=X("tests_failed", FAILED("a"))), C(execution=X("passed", PASSED("a")), oracle=PASS_OK)):
        assert "reasoning" not in (r["summary"] + r["label"]).lower() and all("type" in e for e in r["evidence"])
    r = C(execution=X("tests_failed", FAILED("x::t1", "x::t2")))
    assert r["evidence"][1]["tests"][0]["exception"] == "AssertionError" and r["evidence"][1]["total"] == 2
    assert cls.CATEGORIES.index("inconclusive") and set(cls.LABELS) == set(cls.CATEGORIES)


# ---- aggregation ---------------------------------------------------------------------------------------------------------
def T(model, task, score, cat="passed", lat=100, usage=True, cost=0.0, mock=True, status="completed", judge=None, rubric=None):
    return {"model_key": f"p/{model}#0", "provider": "p", "model": model, "is_mock": mock, "task_slug": task, "status": status, "final_score": score, "classification": {"category": cat},
            "latency_ms": lat, "usage": {"input_tokens": 10, "output_tokens": 5} if usage else None, "cost_usd": cost if usage else None, "judge": judge,
            "score": {"rubric": {"score": rubric}} if rubric is not None else {}}


def test_aggregate_statistics():
    a = agg.aggregate([T("m", "t1", 1.0, lat=100), T("m", "t1", 0.5, "assertion_failure", lat=300), T("m", "t2", 1.0, lat=200, judge={"score": 0.7}), T("m", "t3", None, "provider_error", lat=None, usage=False, status="failed"),
                       T("n", "t1", 0.0, "invalid_format", usage=False)])
    m = {x["model"]: x for x in a["models"]}["m"]
    assert m["mean_score"] == round(2.5 / 3, 4) and m["pass_rate"] == round(2 / 3, 4) and m["n_provider_failures"] == 1 and m["inconsistent_tasks"] == ["t1"]
    assert m["latency_ms"]["p50"] == 200.0 and m["latency_ms"]["n"] == 3 and m["tokens"]["input"] == 30 and m["failure_distribution"]["provider_error"] == 1
    assert m["judge"] == {"mean_score": 0.7, "n": 1, "subjective": True}
    n = {x["model"]: x for x in a["models"]}["n"]
    assert n["tokens"]["trials_missing_usage"] == 1 and n["cost_usd"]["total"] is None and a["contains_mock_results"] is True


def test_aggregate_handles_empty_and_all_failed():
    assert agg.aggregate([])["models"] == []
    r = agg.aggregate([T("x", "t", None, "provider_error", usage=False, status="failed")])["models"][0]
    assert r["mean_score"] is None and r["pass_rate"] is None and r["score_stdev"] is None


# ---- limiter ---------------------------------------------------------------------------------------------------------------
def test_local_limiter():
    lim = LocalLimiter(2)
    assert lim.acquire("p", "a") and lim.acquire("p", "b") and not lim.acquire("p", "c") and lim.acquire("q", "a")
    lim.release("p", "a")
    assert lim.acquire("p", "c")


def test_redis_limiter(monkeypatch):
    import redis
    from app.core.config import get_settings
    from app.evaluation.limiter import RedisLimiter
    try:
        r = redis.Redis.from_url("redis://127.0.0.1:6380/15")
        r.ping()
    except Exception:
        pytest.skip("redis not reachable")
    monkeypatch.setattr(get_settings(), "llm_max_concurrent_per_provider", 2)
    r.delete("evalforge:test:llm:p")
    lim = RedisLimiter(r, "evalforge:test:llm:")
    assert lim.acquire("p", "a") and lim.acquire("p", "b") and not lim.acquire("p", "c")
    lim.release("p", "a")
    assert lim.acquire("p", "c")
    r.delete("evalforge:test:llm:p")
