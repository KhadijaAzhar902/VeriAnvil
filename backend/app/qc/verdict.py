"""Deterministic verdict policy (documented in docs/QC_RULES.md).

POLICY_VERSION changes whenever the logic below changes.

  NO-GO   any *confirmed* finding with severity critical or high
  REVIEW  otherwise, if any confirmed medium finding, any heuristic finding with severity medium or high,
          or the analysis was incomplete (a rule crashed / a file could not be analysed)
  GO      otherwise: no defect was detected by the static rules

GO is NOT a statement of semantic correctness: static rules cannot prove that tests are meaningful or that the
reference solution is correct. Oracle validation (Phase 3) addresses that.
"""
from __future__ import annotations

from collections import Counter
from typing import Iterable

POLICY_VERSION = "verdict-1"
BLOCKING = {"critical", "high"}


def decide(findings: Iterable[dict], rule_errors: list[dict] | None = None) -> dict:
    fs = list(findings)
    blocking = [f for f in fs if f["confidence"] == "confirmed" and f["severity"] in BLOCKING]
    review = [f for f in fs if (f["confidence"] == "confirmed" and f["severity"] == "medium")
              or (f["confidence"] == "heuristic" and f["severity"] in ("medium", "high"))]
    incomplete = bool(rule_errors) or any(f["rule_id"] == "EF-ENG-002" for f in fs)

    if blocking:
        value, driving = "NO-GO", blocking
    elif review or incomplete:
        value, driving = "REVIEW", review
    else:
        value, driving = "GO", []
    reasons = [f"{n} × {rid}" for rid, n in sorted(Counter(f["rule_id"] for f in driving).items())]
    if incomplete and value != "NO-GO":
        reasons.append("analysis incomplete (rule error or unanalysed file)")
    return {"value": value, "policy_version": POLICY_VERSION, "reasons": reasons}
