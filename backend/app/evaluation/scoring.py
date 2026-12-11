"""Deterministic scoring. Same inputs => same score. Subjective (LLM-judge) results are never mixed into these numbers."""
from __future__ import annotations

import math
import re

DEFAULT_ASSERTIONS = [
    {"id": "format", "type": "format_valid", "weight": 0.1},
    {"id": "tests", "type": "tests_pass_ratio", "weight": 0.7},
    {"id": "all_pass", "type": "all_tests_pass", "weight": 0.2},
]
TYPES = {"format_valid": False, "tests_pass_ratio": False, "all_tests_pass": False, "max_code_chars": "value", "response_contains": "value",
         "response_not_contains": "value", "defines_symbol": "name"}


def validate_assertions(items) -> list[str]:
    errs = []
    if not isinstance(items, list) or not items:
        return ["assertions must be a non-empty list"]
    seen = set()
    for i, a in enumerate(items):
        if not isinstance(a, dict) or a.get("type") not in TYPES:
            errs.append(f"assertions[{i}]: unknown type {a.get('type') if isinstance(a, dict) else a!r} (known: {sorted(TYPES)})")
            continue
        w = a.get("weight", 1)
        if not isinstance(w, (int, float)) or isinstance(w, bool) or not math.isfinite(w) or w <= 0:
            errs.append(f"assertions[{i}]: weight must be a positive number")
        need = TYPES[a["type"]]
        if need and a.get(need) in (None, ""):
            errs.append(f"assertions[{i}]: '{need}' is required for type {a['type']}")
        aid = a.get("id") or a["type"]
        if aid in seen:
            errs.append(f"assertions[{i}]: duplicate id {aid!r}")
        seen.add(aid)
    return errs


def test_counts(tests: list[dict]) -> tuple[int, int]:
    passed = sum(1 for t in tests if t["outcome"] in ("passed", "xfailed"))
    judged = sum(1 for t in tests if t["outcome"] in ("passed", "failed", "error", "xfailed", "xpassed"))
    return passed, judged


def score_assertions(assertions: list[dict], *, parse_ok: bool, response_text: str, code: str | None, tests: list[dict], executed: bool) -> dict:
    passed, judged = test_counts(tests)
    results = []
    for a in assertions:
        t, w = a["type"], float(a.get("weight", 1))
        s, detail = 0.0, ""
        if t == "format_valid":
            s, detail = (1.0 if parse_ok else 0.0), "response matched the required structure" if parse_ok else "response did not match the required structure"
        elif t == "tests_pass_ratio":
            s = (passed / judged) if judged else 0.0
            detail = f"{passed}/{judged} tests passed" if executed else "code was not executed"
        elif t == "all_tests_pass":
            s = 1.0 if executed and judged and passed == judged else 0.0
            detail = "every test passed" if s else "at least one test did not pass (or none ran)"
        elif t == "max_code_chars":
            n = len(code or ""); s = 1.0 if code is not None and n <= int(a["value"]) else 0.0; detail = f"{n} chars (limit {a['value']})"
        elif t == "response_contains":
            s = 1.0 if str(a["value"]) in (response_text or "") else 0.0; detail = f"contains {a['value']!r}: {bool(s)}"
        elif t == "response_not_contains":
            s = 0.0 if str(a["value"]) in (response_text or "") else 1.0; detail = f"must not contain {a['value']!r}: {bool(s)}"
        elif t == "defines_symbol":
            s = 1.0 if code and re.search(rf"^\s*(?:def|class)\s+{re.escape(str(a['name']))}\b", code, re.M) else 0.0; detail = f"defines {a['name']!r}: {bool(s)}"
        results.append({"id": a.get("id") or t, "type": t, "weight": w, "score": round(s, 4), "passed": s >= 1.0, "detail": detail})
    total = sum(r["weight"] for r in results)
    final = sum(r["weight"] * r["score"] for r in results) / total if total else 0.0
    return {"assertions": results, "score": round(final, 4), "kind": "deterministic"}


def score_rubric(criteria: list[dict], tests: list[dict], executed: bool) -> dict:
    """Automated criteria are scored from the tests named by `verifier_ref`; manual ones stay unscored (the optional LLM judge reports them separately)."""
    out, scored_w, total_w, acc = [], 0.0, 0.0, 0.0
    for c in criteria:
        w = float(c.get("weight", 0))
        total_w += w
        row = {"id": c["id"], "description": c.get("description", ""), "weight": w, "kind": c.get("kind", "automated"), "score": None, "basis": ""}
        ref = c.get("verifier_ref")
        if c.get("kind", "automated") == "automated" and ref:
            m = [t for t in tests if t["nodeid"].startswith(ref)]
            p, j = test_counts(m)
            if executed and j:
                row["score"], row["basis"] = round(p / j, 4), f"{p}/{j} tests in {ref} passed"
                scored_w += w; acc += w * row["score"]
            else:
                row["basis"] = "no executed tests matched the verifier reference" if executed else "code was not executed"
                scored_w += w if not executed else 0  # not executed => counts as a zero for automated criteria
        else:
            row["basis"] = "manual criterion: not deterministically scorable"
        out.append(row)
    return {"criteria": out, "score": round(acc / scored_w, 4) if scored_w else None, "coverage": round(scored_w / total_w, 4) if total_w else 0.0, "kind": "deterministic"}
