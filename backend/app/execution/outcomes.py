"""Pure classification of a sandbox result into an outcome category. Environment failures are never package verdicts."""
from __future__ import annotations

import hashlib
import json

from app.execution.spec import SandboxResult

PASSED, TESTS_FAILED, NO_TESTS = "passed", "tests_failed", "no_tests"
VERIFIER_ERROR, TIMEOUT, OOM, KILLED = "verifier_error", "timeout", "oom", "killed"
HARNESS_ERROR, INFRA_ERROR, CONFIG_ERROR, CANCELLED = "harness_error", "infra_error", "config_error", "cancelled"
ENV_OUTCOMES = {HARNESS_ERROR, INFRA_ERROR, CONFIG_ERROR, CANCELLED, KILLED}  # not attributable to the package
ALL = [PASSED, TESTS_FAILED, NO_TESTS, VERIFIER_ERROR, TIMEOUT, OOM, KILLED, HARNESS_ERROR, INFRA_ERROR, CONFIG_ERROR, CANCELLED]

_LOCAL_MISSING = "ModuleNotFoundError"


def classify(res: SandboxResult, memory_mb: int) -> str:
    if res.infra_error:
        return INFRA_ERROR
    f = res.frame
    if res.oom_killed:
        return OOM
    if f is None:
        if res.wall_timed_out:
            return TIMEOUT
        if res.exit_code in (137, -9) :
            return OOM if res.oom_killed else KILLED
        return HARNESS_ERROR
    if f.get("stage") == "setup":
        return HARNESS_ERROR
    if f.get("timed_out"):
        return TIMEOUT
    code = f.get("exit_code")
    peak = (f.get("peak_rss_kb") or 0) / 1024
    if code in (-9, 137) or (code is not None and code < 0 and peak >= 0.85 * memory_mb):
        return OOM if peak >= 0.8 * memory_mb else KILLED
    if f.get("collection_errors"):
        return VERIFIER_ERROR
    tests = f.get("tests") or []
    ps = f.get("pytest_exitstatus")
    if ps == 5 or not tests:
        return NO_TESTS if ps in (5, 0, None) else VERIFIER_ERROR
    if ps in (3, 4):  # internal error / usage error
        return VERIFIER_ERROR
    if any(t["outcome"] == "error" for t in tests):
        return VERIFIER_ERROR
    if any(t["outcome"] in ("failed", "xpassed") for t in tests):
        return TESTS_FAILED
    return PASSED if ps == 0 else VERIFIER_ERROR


def digest(outcome: str, tests: list[dict]) -> str:
    """Stable across repeats: node ids + outcomes + category, never durations or messages with addresses."""
    body = json.dumps([outcome, sorted((t["nodeid"], t["outcome"]) for t in tests)], separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


def summarize(tests: list[dict]) -> dict:
    c = {"passed": 0, "failed": 0, "skipped": 0, "error": 0, "xfailed": 0, "xpassed": 0}
    for t in tests:
        c[t["outcome"]] = c.get(t["outcome"], 0) + 1
    c["total"] = len(tests)
    return c


def missing_module(frame: dict | None) -> str | None:
    """Name of a module that could not be imported (collection error / failure text), for environment-limit detection."""
    import re
    if not frame:
        return None
    texts = [str(e.get("message", "")) + str(e.get("detail", "")) for e in frame.get("collection_errors") or []]
    texts += [str(t.get("message", "")) + str(t.get("detail", "")) for t in frame.get("tests") or [] if t["outcome"] in ("error", "failed")]
    for tx in texts:
        m = re.search(r"No module named '([A-Za-z0-9_.]+)'", tx)
        if m:
            return m.group(1).split(".")[0]
    return None
