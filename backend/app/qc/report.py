"""Stable JSON QC report (schema evalforge.qc-report/1)."""
from __future__ import annotations

from collections import Counter

from app.models import EvaluationRun, Finding

REPORT_SCHEMA = "evalforge.qc-report/1"
LIMITATIONS = [
    "Static analysis only: no uploaded code was executed. A GO verdict means no defect was detected by the rules in this ruleset, "
    "not that tasks are solvable, tests are meaningful or the reference solution is correct (oracle validation: Phase 3).",
    "Findings with confidence 'heuristic' are pattern-based warnings and may be false positives; 'confirmed' findings are objectively present conditions.",
    "Requirement coverage is annotation-based traceability, not proof of validation.",
]


def finding_dict(f: Finding) -> dict:
    return {
        "id": str(f.id), "rule_id": f.rule_id, "title": f.title, "category": f.category, "severity": f.severity,
        "confidence": f.confidence, "message": f.message, "file": f.file_path, "task": f.task_slug,
        "evidence": f.evidence, "remediation": f.remediation, "fingerprint": f.fingerprint,
    }


def build_report(run: EvaluationRun, findings: list[Finding], generated_at: str) -> dict:
    v = run.version
    s = run.summary or {}
    return {
        "schema": REPORT_SCHEMA,
        "generated_at": generated_at,
        "benchmark": {"id": str(run.benchmark_id), "slug": run.benchmark.slug, "name": run.benchmark.name},
        "package": {"version": v.version if v else None, "sha256": v.sha256 if v else None, "size_bytes": v.size_bytes if v else None,
                    "file_count": v.file_count if v else None, "task_count": v.task_count if v else None},
        "run": {"id": str(run.id), "status": run.status, "ruleset_version": run.ruleset_version, "attempts": run.attempts,
                "started_at": run.started_at.isoformat() if run.started_at else None,
                "finished_at": run.finished_at.isoformat() if run.finished_at else None, "error": run.error},
        "verdict": s.get("verdict") or ({"value": run.verdict} if run.verdict else None),
        "summary": {k: s.get(k) for k in ("counts", "rules_executed", "rule_errors", "coverage", "tasks_analyzed", "tasks_total") if k in s},
        "findings": [finding_dict(f) for f in findings],
        "limitations": LIMITATIONS,
    }


def count_findings(findings: list[dict]) -> dict:
    return {
        "total": len(findings),
        "by_severity": dict(Counter(f["severity"] for f in findings)),
        "by_category": dict(Counter(f["category"] for f in findings)),
        "by_confidence": dict(Counter(f["confidence"] for f in findings)),
    }
