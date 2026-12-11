"""Version-to-version comparison. Findings are matched by their stable fingerprint (rule + task + file + key evidence), which
does not depend on the version label, so the same condition in two versions is recognised as the same finding."""
from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import BenchmarkVersion, EvaluationRun, Finding, Rubric, RunKind, SEVERITY_ORDER, Task


class CompareError(ValueError):
    pass


def _h(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:16]


def latest_run(db: Session, version_id: uuid.UUID, kind: str) -> EvaluationRun | None:
    return db.scalar(select(EvaluationRun).where(EvaluationRun.version_id == version_id, EvaluationRun.kind == kind, EvaluationRun.status == "completed")
                     .order_by(EvaluationRun.finished_at.desc(), EvaluationRun.created_at.desc()).limit(1))


def _findings(db: Session, run: EvaluationRun | None) -> dict[str, dict]:
    if run is None:
        return {}
    out = {}
    for f in db.scalars(select(Finding).where(Finding.run_id == run.id)):
        out[f.fingerprint] = {"fingerprint": f.fingerprint, "rule_id": f.rule_id, "severity": f.severity, "category": f.category, "confidence": f.confidence,
                              "task": f.task_slug, "file": f.file_path, "title": f.title, "message": f.message, "remediation": f.remediation}
    return out


def diff_findings(base: dict[str, dict], cand: dict[str, dict]) -> dict:
    new = [cand[k] for k in cand if k not in base]
    resolved = [base[k] for k in base if k not in cand]
    unchanged, changed = [], []
    for k in base.keys() & cand.keys():
        b, c = base[k], cand[k]
        if b["severity"] == c["severity"]:
            unchanged.append(c)
        else:
            direction = "escalated" if SEVERITY_ORDER.get(c["severity"], 0) > SEVERITY_ORDER.get(b["severity"], 0) else "reduced"
            changed.append({**c, "from_severity": b["severity"], "to_severity": c["severity"], "direction": direction})
    key = lambda f: (-SEVERITY_ORDER.get(f["severity"], 0), f["rule_id"], f.get("task") or "", f.get("file") or "")  # noqa: E731
    return {"new": sorted(new, key=key), "resolved": sorted(resolved, key=key), "unchanged": sorted(unchanged, key=key), "severity_changed": sorted(changed, key=key)}


def _tasks(db: Session, v: BenchmarkVersion) -> dict[str, dict]:
    out = {}
    for t in db.scalars(select(Task).where(Task.version_id == v.id)):
        rub = db.scalar(select(Rubric).where(Rubric.task_id == t.id))
        crit = {c.get("id"): {"weight": c.get("weight"), "description": c.get("description"), "kind": c.get("kind")} for c in (rub.criteria if rub else []) if isinstance(c, dict)}
        out[t.slug] = {"title": t.title, "instructions_hash": _h(t.instructions), "spec_hash": _h(t.spec), "criteria": crit, "environment": t.environment}
    return out


def diff_tasks(base: dict[str, dict], cand: dict[str, dict]) -> dict:
    added = sorted(cand.keys() - base.keys())
    removed = sorted(base.keys() - cand.keys())
    changed = []
    for slug in sorted(base.keys() & cand.keys()):
        b, c = base[slug], cand[slug]
        what = []
        if b["instructions_hash"] != c["instructions_hash"]:
            what.append("instructions")
        if b["spec_hash"] != c["spec_hash"]:
            what.append("task specification")
        if b["environment"] != c["environment"]:
            what.append("environment limits")
        rub = diff_rubric(b["criteria"], c["criteria"])
        if rub:
            what.append("rubric")
        if what:
            changed.append({"task": slug, "changed": what, "rubric": rub})
    return {"added": added, "removed": removed, "changed": changed, "unchanged": sorted(s for s in base.keys() & cand.keys() if s not in {x["task"] for x in changed})}


def diff_rubric(b: dict, c: dict) -> list[dict]:
    out = []
    for k in sorted(c.keys() - b.keys()):
        out.append({"criterion": k, "change": "added", "weight": c[k]["weight"]})
    for k in sorted(b.keys() - c.keys()):
        out.append({"criterion": k, "change": "removed", "weight": b[k]["weight"]})
    for k in sorted(b.keys() & c.keys()):
        if b[k]["weight"] != c[k]["weight"]:
            out.append({"criterion": k, "change": "weight", "from": b[k]["weight"], "to": c[k]["weight"]})
        elif b[k]["description"] != c[k]["description"] or b[k]["kind"] != c[k]["kind"]:
            out.append({"criterion": k, "change": "definition"})
    return out


def diff_manifest(b: dict, c: dict) -> list[dict]:
    out = []
    for k in sorted((b.keys() | c.keys()) - {"tasks"}):
        if b.get(k) != c.get(k):
            out.append({"field": k, "from": b.get(k), "to": c.get(k)})
    return out


def _runtime(db: Session, v: BenchmarkVersion) -> dict:
    run = latest_run(db, v.id, RunKind.oracle.value)
    if run is None:
        return {"run_id": None, "verdict": None, "tasks": {}}
    tasks = {slug: (d or {}).get("verdict") for slug, d in ((run.summary or {}).get("tasks") or {}).items()}
    return {"run_id": str(run.id), "verdict": run.verdict, "tasks": tasks}


def _impact(res: dict) -> list[dict]:
    """Plain-language consequences, each tied to the evidence that triggered it."""
    out = []
    f = res["findings"]
    crit_new = [x for x in f["new"] + [y for y in f["severity_changed"] if y["direction"] == "escalated"] if x["severity"] == "critical"]
    if crit_new:
        out.append({"level": "blocking", "text": f"{len(crit_new)} critical finding(s) were introduced or escalated; the candidate should not ship until they are fixed.",
                    "evidence": [x["rule_id"] for x in crit_new]})
    if f["new"] and not crit_new:
        out.append({"level": "attention", "text": f"{len(f['new'])} new finding(s) appeared; review them before relying on this version.", "evidence": sorted({x["rule_id"] for x in f["new"]})})
    if f["resolved"]:
        out.append({"level": "positive", "text": f"{len(f['resolved'])} finding(s) from the base version are resolved.", "evidence": sorted({x["rule_id"] for x in f["resolved"]})})
    sv = res["static_verdict"]
    if sv["from"] and sv["to"] and sv["from"] != sv["to"]:
        order = {"GO": 0, "REVIEW": 1, "NO-GO": 2}
        out.append({"level": "blocking" if order.get(sv["to"], 0) > order.get(sv["from"], 0) else "positive",
                    "text": f"Static verdict changed {sv['from']} -> {sv['to']}.", "evidence": [sv]})
    rv = res["runtime"]
    if rv["verdict"]["from"] and rv["verdict"]["to"] and rv["verdict"]["from"] != rv["verdict"]["to"]:
        out.append({"level": "blocking" if rv["verdict"]["to"] != "PASS" else "positive", "text": f"Runtime validation changed {rv['verdict']['from']} -> {rv['verdict']['to']}.", "evidence": [rv["verdict"]]})
    for t in res["tasks"]["changed"]:
        out.append({"level": "attention", "text": f"Task '{t['task']}' changed ({', '.join(t['changed'])}); evaluation scores for this task are not comparable with results from the base version.", "evidence": [t]})
    if res["tasks"]["removed"]:
        out.append({"level": "attention", "text": f"{len(res['tasks']['removed'])} task(s) were removed; their history cannot be compared.", "evidence": res["tasks"]["removed"]})
    if res["tasks"]["added"]:
        out.append({"level": "info", "text": f"{len(res['tasks']['added'])} task(s) were added; they have no baseline.", "evidence": res["tasks"]["added"]})
    if res["missing"]:
        out.append({"level": "attention", "text": "Some data needed for a complete comparison is missing: " + "; ".join(res["missing"]), "evidence": res["missing"]})
    return out


def compare_versions(db: Session, base_id: uuid.UUID, cand_id: uuid.UUID) -> dict:
    base, cand = db.get(BenchmarkVersion, base_id), db.get(BenchmarkVersion, cand_id)
    if not base or not cand:
        raise CompareError("version not found")
    if base.benchmark_id != cand.benchmark_id:
        raise CompareError("versions belong to different benchmarks")
    if base.id == cand.id:
        raise CompareError("base and candidate are the same version")
    missing = []
    qb, qc = latest_run(db, base.id, RunKind.qc.value), latest_run(db, cand.id, RunKind.qc.value)
    if qb is None:
        missing.append(f"no completed static QC run for base {base.version}")
    if qc is None:
        missing.append(f"no completed static QC run for candidate {cand.version}")
    fb, fc = _findings(db, qb), _findings(db, qc)
    findings = diff_findings(fb, fc) if (qb and qc) else {"new": [], "resolved": [], "unchanged": [], "severity_changed": []}
    rb, rc = _runtime(db, base), _runtime(db, cand)
    if rb["run_id"] is None:
        missing.append(f"no completed runtime validation for base {base.version}")
    if rc["run_id"] is None:
        missing.append(f"no completed runtime validation for candidate {cand.version}")
    tb, tc = _tasks(db, base), _tasks(db, cand)
    rt_tasks = []
    for slug in sorted(rb["tasks"].keys() | rc["tasks"].keys()):
        rt_tasks.append({"task": slug, "from": rb["tasks"].get(slug), "to": rc["tasks"].get(slug), "changed": rb["tasks"].get(slug) != rc["tasks"].get(slug)})
    res = {
        "schema": "evalforge.version-diff/1",
        "benchmark_id": str(base.benchmark_id),
        "base": {"id": str(base.id), "version": base.version, "sha256": base.sha256, "qc_run_id": str(qb.id) if qb else None},
        "candidate": {"id": str(cand.id), "version": cand.version, "sha256": cand.sha256, "qc_run_id": str(qc.id) if qc else None},
        "identical_content": base.sha256 == cand.sha256,
        "counts": {k: len(v) for k, v in findings.items()},
        "findings": findings,
        "static_verdict": {"from": qb.verdict if qb else None, "to": qc.verdict if qc else None},
        "manifest": diff_manifest(base.manifest or {}, cand.manifest or {}),
        "tasks": diff_tasks(tb, tc),
        "runtime": {"verdict": {"from": rb["verdict"], "to": rc["verdict"]}, "tasks": rt_tasks},
        "missing": missing,
    }
    res["impact"] = _impact(res)
    return res
