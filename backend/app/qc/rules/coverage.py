"""Requirement coverage indicators.

Convention: a test file states which requirement ids it exercises with a comment `# covers: R1, R2`.
This is a declared-traceability check, NOT proof that a test really validates the requirement.
"""
import re

from app.qc.engine import QCContext, Rule, TaskCtx, rule
from app.qc.rules._util import task_py

COVERS = re.compile(r"covers:[ \t]*([A-Za-z0-9_.,\t -]+)")


def covered_ids(ctx: QCContext, t: TaskCtx) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for f in [ctx.ref(p) for role, p in ctx.task_refs(t) if role == "test"]:
        text = ctx.pkg.text(f) if f and ctx.pkg.has(f) else None
        for m in COVERS.finditer(text or ""):
            for rid in re.split(r"[,\s]+", m.group(1).strip()):
                if rid:
                    out.setdefault(rid, []).append(f)
    return out


def coverage_summary(ctx: QCContext) -> dict:
    total = covered = 0
    per_task = {}
    for t in ctx.valid_tasks:
        reqs = [q.id for q in t.spec.requirements]
        cov = covered_ids(ctx, t)
        c = sum(1 for q in reqs if q in cov)
        total += len(reqs)
        covered += c
        per_task[t.label] = {"requirements": len(reqs), "annotated": c}
    return {"requirements_total": total, "requirements_annotated": covered,
            "ratio": round(covered / total, 4) if total else None, "per_task": per_task,
            "note": "Annotation-based traceability indicator; does not prove tests validate the requirement."}


@rule("EF-COV-001", title="Requirement not traced to any test", category="coverage", severity="medium", confidence="heuristic",
      description="No test file carries a `# covers: <id>` annotation for this requirement.",
      remediation="Add a test for the requirement and annotate it, or remove the requirement if it is not verifiable.")
def untraced(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        cov = covered_ids(ctx, t)
        for q in t.spec.requirements:
            if q.id not in cov:
                yield r.finding(f"requirement {q.id} ('{q.text[:80]}') is not covered by any annotated test", file="manifest.json",
                                task=t.id, evidence={"requirement": q.id}, key=q.id)


@rule("EF-COV-002", title="Test annotation references an unknown requirement", category="coverage", severity="medium", confidence="confirmed",
      description="A `# covers:` annotation names a requirement id the task does not declare.",
      remediation="Fix the id or declare the requirement.")
def unknown_cover(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        known = {q.id for q in t.spec.requirements}
        for rid, files in covered_ids(ctx, t).items():
            if rid not in known:
                yield r.finding(f"annotation covers '{rid}' which the task does not declare", file=files[0], task=t.id,
                                evidence={"requirement": rid, "declared": sorted(known)}, key=rid)
