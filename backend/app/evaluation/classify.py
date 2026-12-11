"""Evidence-driven failure classification. Categories describe OBSERVABLE behaviour only; no category claims a cause of
reasoning. Each classification carries the supporting evidence and a confidence in [0, 1] that reflects how direct that evidence is."""
from __future__ import annotations

import re

CATEGORIES = ["passed", "assertion_failure", "implementation_failure", "instruction_following", "invalid_format", "benchmark_defect",
              "provider_error", "infrastructure_error", "timeout", "resource_limit", "inconclusive"]
LABELS = {
    "passed": "All tests passed", "assertion_failure": "Failed assertions (wrong results)", "implementation_failure": "Implementation errors (exceptions / invalid code)",
    "instruction_following": "Instruction-following failure", "invalid_format": "Invalid response format", "benchmark_defect": "Possible verifier/benchmark defect",
    "provider_error": "Provider error", "infrastructure_error": "Infrastructure error", "timeout": "Timeout", "resource_limit": "Resource limit exceeded", "inconclusive": "Inconclusive",
}
UNRELIABLE_ORACLE = {"EF-RUN-001", "EF-RUN-004", "EF-RUN-005", "EF-RUN-013"}


def _c(cat, conf, summary, evidence):
    return {"category": cat, "label": LABELS[cat], "confidence": round(conf, 2), "summary": summary, "evidence": evidence}


def _failures(tests):
    return [t for t in tests if t["outcome"] in ("failed", "error")]


def _exc_name(t) -> str:
    m = (t.get("message") or "").strip()
    return m.split(":", 1)[0].split()[0] if m else "unknown"


def classify(*, provider_error: dict | None, parse: dict | None, execution: dict | None, oracle: dict | None, identical_to_reference: bool = False) -> dict:
    # 1. the model never produced an answer because of the provider
    if provider_error:
        k = provider_error.get("kind")
        return _c("provider_error", 0.97, f"The provider call failed ({k}); this is not evidence about the model's ability.",
                  [{"type": "provider_error", "kind": k, "attempts": provider_error.get("attempts"), "message": provider_error.get("message")}])
    # 2. the answer could not be parsed into candidate code
    if parse is not None and not parse.get("ok"):
        return _c("invalid_format", 0.95, "The response did not match the required output format, so no code could be extracted.",
                  [{"type": "parse_errors", "errors": parse.get("errors", [])}])
    if execution is None:
        return _c("inconclusive", 0.5, "No execution result is available for this trial.", [{"type": "missing", "detail": "execution did not run"}])
    out, tests, summ = execution.get("outcome"), execution.get("tests") or [], execution.get("summary") or {}
    ev_exec = {"type": "execution", "outcome": out, "error": execution.get("error")}
    if out in ("infra_error", "harness_error", "config_error", "killed", "cancelled"):
        return _c("infrastructure_error", 0.9, "The sandbox could not produce a result attributable to the generated code.", [ev_exec])
    if out == "timeout":
        return _c("timeout", 0.9, "The generated code exceeded the sandbox time limit. The cause (e.g. non-terminating loop vs. slow algorithm) is not determined.", [ev_exec])
    if out == "oom":
        return _c("resource_limit", 0.9, "The generated code exceeded the sandbox memory limit.", [ev_exec])
    oracle_rules = set((oracle or {}).get("rules") or [])
    oracle_note = None
    if oracle is None:
        oracle_note = "no runtime validation exists for this benchmark version"
    elif oracle.get("verdict") != "PASS":
        oracle_note = f"the benchmark's runtime validation verdict is {oracle.get('verdict')}"
    # 3. collection/verifier errors with the candidate in place
    if out in ("verifier_error", "no_tests"):
        errs = summ.get("collection_errors") or []
        text = " ".join(str(e.get("message", "")) + " " + str(e.get("detail", "")) for e in errs) + " ".join(str(t.get("message", "")) for t in tests)
        ev = [ev_exec, {"type": "collection_errors", "errors": [(str(e.get("message", "")) + " " + str(e.get("detail", "")).strip()[-400:]).strip() for e in errs[:3]]}]
        if oracle_rules & UNRELIABLE_ORACLE:
            return _c("benchmark_defect", 0.6, "The verifier errored and the benchmark's own validation already reported problems.", ev + [{"type": "oracle_rules", "rules": sorted(oracle_rules)}])
        if re.search(r"SyntaxError|IndentationError|TabError", text):
            return _c("implementation_failure", 0.9, "The generated code is not valid Python.", ev)
        if re.search(r"cannot import name|has no attribute|No module named 'solution'", text):
            return _c("instruction_following", 0.8, "The code did not define the name the task requires.", ev)
        if re.search(r"No module named", text):
            return _c("instruction_following", 0.7, "The code imports a module that the task statement says is unavailable.", ev)
        if out == "no_tests":
            return _c("inconclusive", 0.5, "No tests ran with the candidate in place.", ev)
        return _c("inconclusive", 0.5, "The verifier errored for a reason that cannot be attributed to the generated code with the evidence available.", ev)
    fails = _failures(tests)
    passed = sum(1 for t in tests if t["outcome"] == "passed")
    if out == "passed":
        reliability = 0.9 if oracle and oracle.get("verdict") == "PASS" else 0.6
        if oracle_rules & {"EF-RUN-006", "EF-RUN-014"}:
            reliability = 0.35
        s = "All tests passed." + (f" Caveat: {oracle_note}." if oracle_note else "") + (" The benchmark has a known weak-verifier finding, so a pass is weak evidence." if reliability < 0.4 else "")
        return _c("passed", reliability, s, [ev_exec, {"type": "tests", "passed": passed, "total": len(tests)}])
    # 4. tests failed
    ev_tests = {"type": "failed_tests", "tests": [{"nodeid": t["nodeid"], "exception": _exc_name(t), "message": (t.get("message") or "")[:200]} for t in fails[:10]], "passed": passed, "total": len(tests)}
    if identical_to_reference:
        return _c("benchmark_defect", 0.95, "The candidate is identical to the reference solution yet fails the tests.", [ev_exec, ev_tests, {"type": "identical_to_reference"}])
    if oracle_rules & {"EF-RUN-001", "EF-RUN-005"}:
        return _c("benchmark_defect", 0.6, "Tests failed, but the benchmark's own validation found that the reference solution fails or the tests are flaky; the failure may not be the model's.",
                  [ev_exec, ev_tests, {"type": "oracle_rules", "rules": sorted(oracle_rules & {"EF-RUN-001", "EF-RUN-005"})}])
    non_assert = [t for t in fails if _exc_name(t) not in ("AssertionError", "assert")]
    base = 0.9 if oracle and oracle.get("verdict") == "PASS" else 0.65
    if fails and len(non_assert) * 2 > len(fails):
        ev_tests["exception_types"] = sorted({_exc_name(t) for t in non_assert})
        return _c("implementation_failure", min(base, 0.85), "Most failing tests raised exceptions (not assertion mismatches), which indicates the generated code crashed.", [ev_exec, ev_tests])
    return _c("assertion_failure", base, "The code ran but produced results that failed the test assertions.", [ev_exec, ev_tests] + ([{"type": "note", "detail": oracle_note}] if oracle_note else []))
