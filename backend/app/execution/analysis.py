"""Deterministic per-task and per-run analysis of finished jobs. Pure functions over plain dicts (no DB / Docker)."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.execution import outcomes as oc

PASS, FAIL, INCONCLUSIVE = "PASS", "FAIL", "INCONCLUSIVE"


@dataclass
class Job:
    task: str
    control_id: str  # "" = oracle
    repeat: int
    outcome: str
    digest: str | None
    tests: list[dict] = field(default_factory=list)
    error: str | None = None
    missing_module: str | None = None
    expected_failures: list[str] = field(default_factory=list)
    identical_to_oracle: bool = False  # control file bytes equal the reference solution


@dataclass
class Finding:
    rule_id: str
    task: str
    message: str
    evidence: dict
    control: str = ""


def _failed_ids(tests: list[dict]) -> list[str]:
    return sorted(t["nodeid"] for t in tests if t["outcome"] in ("failed", "error"))


def _control_state(jobs: list[Job]) -> tuple[str, str, dict]:
    """-> (state, rule_id, evidence). state: rejected | accepted | invalid | unexpected | flaky | env | identical"""
    outs = {j.outcome for j in jobs}
    ev = {"outcomes": [j.outcome for j in jobs], "digests": [j.digest for j in jobs]}
    if outs & oc.ENV_OUTCOMES or outs & {oc.INFRA_ERROR}:
        return "env", "EF-RUN-010", ev
    if len({j.digest for j in jobs}) > 1:
        return "flaky", "EF-RUN-005", ev
    j = jobs[0]
    if j.outcome == oc.PASSED:
        if j.identical_to_oracle:
            return "identical", "EF-RUN-014", ev
        return "accepted", "EF-RUN-006", ev
    if j.outcome in (oc.VERIFIER_ERROR, oc.NO_TESTS, oc.TIMEOUT, oc.OOM):
        return "invalid", "EF-RUN-007", {**ev, "failed_tests": _failed_ids(j.tests)}
    failed = _failed_ids(j.tests)
    exp = j.expected_failures
    if exp and not any(any(e in n for e in exp) for n in failed):
        return "unexpected", "EF-RUN-008", {**ev, "failed_tests": failed, "expected": exp}
    return "rejected", "", {**ev, "failed_tests": failed, "expected": exp}


def analyze_task(task: str, jobs: list[Job]) -> tuple[str, list[Finding], dict]:
    """-> (PASS|FAIL|INCONCLUSIVE, findings, detail)"""
    findings: list[Finding] = []
    verdict = PASS
    oracle = [j for j in jobs if j.control_id == ""]
    detail: dict = {"oracle": {}, "controls": {}}

    def worsen(v: str) -> None:
        nonlocal verdict
        if v == FAIL or (v == INCONCLUSIVE and verdict == PASS):
            verdict = v

    if not oracle:
        return INCONCLUSIVE, [Finding("EF-RUN-010", task, "No oracle job was recorded for this task.", {})], detail
    outs = [j.outcome for j in oracle]
    oracle_digest = oracle[0].digest
    detail["oracle"] = {"outcomes": outs, "consistent": len({j.digest for j in oracle}) == 1}
    env = [j for j in oracle if j.outcome in oc.ENV_OUTCOMES]
    if env:
        mm = next((j.missing_module for j in oracle if j.missing_module), None)
        worsen(INCONCLUSIVE)
        findings.append(Finding("EF-RUN-010", task, "The oracle run failed for an environment/infrastructure reason; this says nothing about the package.",
                                {"outcomes": outs, "error": next((j.error for j in env if j.error), None)}))
    elif len({j.digest for j in oracle}) > 1:
        worsen(FAIL)
        findings.append(Finding("EF-RUN-005", task, "The oracle produced different results across repeats: the tests are flaky or non-deterministic.",
                                {"outcomes": outs, "digests": [j.digest for j in oracle]}))
    else:
        o = oracle[0]
        if o.outcome == oc.TESTS_FAILED:
            worsen(FAIL)
            findings.append(Finding("EF-RUN-001", task, "The reference solution fails its own tests.", {"failed_tests": _failed_ids(o.tests), "outcome": o.outcome}))
        elif o.outcome == oc.TIMEOUT:
            worsen(FAIL)
            findings.append(Finding("EF-RUN-002", task, "The oracle run exceeded its time limit.", {"outcome": o.outcome}))
        elif o.outcome == oc.OOM:
            worsen(FAIL)
            findings.append(Finding("EF-RUN-003", task, "The oracle run exceeded its memory limit.", {"outcome": o.outcome}))
        elif o.outcome == oc.VERIFIER_ERROR:
            if o.missing_module:
                worsen(INCONCLUSIVE)
                findings.append(Finding("EF-RUN-011", task, f"Tests need module '{o.missing_module}', which is not available in the trusted offline runtime.",
                                        {"module": o.missing_module}))
            else:
                worsen(FAIL)
                findings.append(Finding("EF-RUN-004", task, "The verifier itself errored (collection/import/fixture error) with the reference solution.",
                                        {"failed_tests": _failed_ids(o.tests), "error": o.error}))
        elif o.outcome == oc.NO_TESTS:
            worsen(FAIL)
            findings.append(Finding("EF-RUN-013", task, "No tests were collected or executed.", {}))
        elif o.outcome == oc.PASSED:
            sk = [t["nodeid"] for t in o.tests if t["outcome"] == "skipped"]
            if sk:
                findings.append(Finding("EF-RUN-012", task, f"{len(sk)} test(s) were skipped on the oracle run, so they verified nothing.", {"skipped": sk}))
    by_ctrl: dict[str, list[Job]] = {}
    for j in jobs:
        if j.control_id:
            by_ctrl.setdefault(j.control_id, []).append(j)
    rejected_valid = 0
    for cid, cj in sorted(by_ctrl.items()):
        state, rule, ev = _control_state(cj)
        detail["controls"][cid] = {"state": state, **ev}
        if state == "rejected":
            rejected_valid += 1
            continue
        msg = {
            "env": "Negative control could not run because of an environment failure; it does not count as rejected.",
            "flaky": "Negative control produced inconsistent results across repeats.",
            "accepted": "Weak verifier: a known-incorrect solution passes every test.",
            "identical": "Negative control is indistinguishable from the oracle (same results).",
            "invalid": "Negative control is invalid: it failed by timeout, crash or verifier error rather than by wrong behaviour.",
            "unexpected": "Negative control failed, but not the tests it was expected to fail.",
        }[state]
        findings.append(Finding(rule, task, msg, ev, cid))
        worsen({"env": INCONCLUSIVE, "invalid": INCONCLUSIVE, "unexpected": INCONCLUSIVE, "identical": INCONCLUSIVE}.get(state, FAIL))
    if not by_ctrl:
        findings.append(Finding("EF-RUN-009", task, "No negative controls are declared, so verifier strength could not be measured.", {}))
    if rejected_valid == 0:
        worsen(INCONCLUSIVE)
    detail["valid_rejected_controls"] = rejected_valid
    return verdict, findings, detail


def run_verdict(task_verdicts: dict[str, str]) -> str:
    vs = list(task_verdicts.values())
    if FAIL in vs:
        return FAIL
    if not vs or INCONCLUSIVE in vs:
        return INCONCLUSIVE
    return PASS


def explain(verdict: str, task_verdicts: dict[str, str]) -> str:
    n = len(task_verdicts)
    c = {v: sum(1 for x in task_verdicts.values() if x == v) for v in (PASS, FAIL, INCONCLUSIVE)}
    base = f"{c[PASS]}/{n} tasks passed, {c[FAIL]} failed, {c[INCONCLUSIVE]} inconclusive."
    tail = {
        PASS: " The reference solutions pass, and known-incorrect controls are rejected. This is evidence of verifier consistency, not a proof of correctness.",
        FAIL: " At least one task has a definite defect in its tests, reference solution or controls.",
        INCONCLUSIVE: " At least one task could not be conclusively validated (environment limits, invalid or missing controls).",
    }[verdict]
    return base + tail
