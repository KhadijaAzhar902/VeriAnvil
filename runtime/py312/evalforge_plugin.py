"""pytest plugin: records structured per-test outcomes to a JSON file. Part of the TRUSTED harness.

Note: it runs inside the same process as the (untrusted-in-future) tests, so for hostile workloads the results channel
is not tamper-proof. Phase 3 only executes allow-listed synthetic fixtures; see docs/EXECUTION.md.
"""
import json
import os

MAX_TEXT = 4000
_tests = []
_collection_errors = []


def _clip(s, n=MAX_TEXT):
    s = "" if s is None else str(s)
    return s if len(s) <= n else s[:n] + f"...[truncated {len(s) - n} chars]"


def _crash_message(report):
    try:
        return _clip(report.longrepr.reprcrash.message, 500)
    except Exception:  # noqa: BLE001
        return None


def pytest_runtest_logreport(report):
    outcome = None
    if report.when == "call":
        if hasattr(report, "wasxfail"):
            outcome = "xfailed" if report.skipped else "xpassed"
        else:
            outcome = report.outcome  # passed | failed | skipped
    elif report.when == "setup" and report.outcome in ("failed", "skipped"):
        outcome = "error" if report.outcome == "failed" else "skipped"
    elif report.when == "teardown" and report.outcome == "failed":
        outcome = "error"
    if outcome is None:
        return
    entry = {"nodeid": report.nodeid, "outcome": outcome, "phase": report.when, "duration_s": round(report.duration, 4)}
    if outcome in ("failed", "error"):
        entry["message"] = _crash_message(report)
        entry["detail"] = _clip(getattr(report, "longreprtext", ""))
    elif outcome == "skipped":
        try:
            entry["message"] = _clip(report.longrepr[2], 300)
        except Exception:  # noqa: BLE001
            entry["message"] = None
    _tests.append(entry)


def pytest_collectreport(report):
    if report.failed:
        _collection_errors.append({"nodeid": report.nodeid, "detail": _clip(getattr(report, "longreprtext", ""))})


def pytest_sessionfinish(session, exitstatus):
    path = os.environ.get("EVALFORGE_RESULTS")
    if not path:
        return
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"exitstatus": int(exitstatus), "collected": getattr(session, "testscollected", 0),
                       "tests": _tests, "collection_errors": _collection_errors}, fh)
    except OSError:
        pass
