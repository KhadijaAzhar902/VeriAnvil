import math
from collections import Counter

from app.qc.engine import QCContext, Rule, rule


def _tasks_with_rubric(ctx: QCContext):
    for t in ctx.valid_tasks:
        if t.spec.rubric:
            n = ctx.ref(t.spec.rubric)
            if n and ctx.pkg.has(n):
                yield t, n, ctx.rubric(t.spec.rubric)


@rule("EF-RUB-001", title="Rubric is not valid JSON", category="rubric", severity="high", confidence="confirmed",
      description="Rubric files must be UTF-8 JSON.", remediation="Fix the JSON syntax of the rubric file.")
def rubric_json(ctx: QCContext, r: Rule):
    for t, n, (_, _, err) in _tasks_with_rubric(ctx):
        if err == "json":
            yield r.finding(f"{n} is not valid JSON", file=n, task=t.id)


@rule("EF-RUB-002", title="Rubric schema violation", category="rubric", severity="high", confidence="confirmed",
      description="Rubric must be {name, max_score?, criteria:[{id, description, weight, kind?, verifier_ref?}]} with no unknown fields.",
      remediation="Fix the rubric structure; see docs/MANIFEST.md.")
def rubric_schema(ctx: QCContext, r: Rule):
    for t, n, (_, _, err) in _tasks_with_rubric(ctx):
        if err and err.startswith("schema:"):
            yield r.finding(f"{n}: {err[7:]}", file=n, task=t.id, evidence={"errors": err[7:].split("; ")})


@rule("EF-RUB-003", title="Rubric weights do not sum to 1", category="rubric", severity="high", confidence="confirmed",
      description="Criterion weights are fractions of the total score and must sum to 1.0 (tolerance 1e-6).",
      remediation="Rescale the weights so they sum to exactly 1.0.")
def weights_sum(ctx: QCContext, r: Rule):
    for t, n, (rb, _, _) in _tasks_with_rubric(ctx):
        if rb and rb.criteria:
            ws = [c.weight for c in rb.criteria]
            if all(math.isfinite(w) for w in ws) and abs(sum(ws) - 1.0) > 1e-6:
                yield r.finding(f"weights sum to {sum(ws):.6g}, expected 1", file=n, task=t.id,
                                evidence={"sum": round(sum(ws), 9), "weights": {c.id: c.weight for c in rb.criteria}})


@rule("EF-RUB-004", title="Non-positive or non-finite criterion weight", category="rubric", severity="high", confidence="confirmed",
      description="Weights must be finite and > 0; negative weights let failures raise the score.",
      remediation="Use positive weights, or remove the criterion.")
def weights_positive(ctx: QCContext, r: Rule):
    for t, n, (rb, _, _) in _tasks_with_rubric(ctx):
        for c in (rb.criteria if rb else []):
            if not math.isfinite(c.weight) or c.weight <= 0:
                yield r.finding(f"criterion '{c.id}' has weight {c.weight}", file=n, task=t.id,
                                evidence={"criterion": c.id, "weight": c.weight}, key=c.id)


@rule("EF-RUB-005", title="Duplicate criterion ids", category="rubric", severity="medium", confidence="confirmed",
      description="Criterion ids identify scores in reports and must be unique.", remediation="Rename duplicate criterion ids.")
def dup_criteria(ctx: QCContext, r: Rule):
    for t, n, (rb, _, _) in _tasks_with_rubric(ctx):
        if rb:
            for cid, k in Counter(c.id for c in rb.criteria).items():
                if k > 1:
                    yield r.finding(f"criterion id '{cid}' appears {k} times", file=n, task=t.id, evidence={"criterion": cid, "count": k}, key=cid)


@rule("EF-RUB-006", title="Rubric has no criteria", category="rubric", severity="high", confidence="confirmed",
      description="An empty rubric cannot score anything.", remediation="Add criteria.")
def empty_rubric(ctx: QCContext, r: Rule):
    for t, n, (rb, _, _) in _tasks_with_rubric(ctx):
        if rb and not rb.criteria:
            yield r.finding("criteria list is empty", file=n, task=t.id)


@rule("EF-RUB-007", title="Rubric verifier_ref points to a missing file", category="rubric", severity="high", confidence="confirmed",
      description="An automated criterion references a verifier file that is not in the package.",
      remediation="Point verifier_ref at an existing package file.")
def rubric_refs(ctx: QCContext, r: Rule):
    for t, n, (rb, _, _) in _tasks_with_rubric(ctx):
        for c in (rb.criteria if rb else []):
            if c.verifier_ref:
                p = ctx.ref(c.verifier_ref)
                if p is None or not ctx.pkg.has(p):
                    yield r.finding(f"criterion '{c.id}' references '{c.verifier_ref}' which does not exist", file=n, task=t.id,
                                    evidence={"criterion": c.id, "verifier_ref": c.verifier_ref}, key=c.id)


@rule("EF-RUB-008", title="Automated criterion has no verifier_ref", category="rubric", severity="medium", confidence="confirmed",
      description="kind=automated criteria must say which package file scores them.",
      remediation="Add verifier_ref, or set kind to 'manual'.")
def automated_without_ref(ctx: QCContext, r: Rule):
    for t, n, (rb, _, _) in _tasks_with_rubric(ctx):
        for c in (rb.criteria if rb else []):
            if c.kind == "automated" and not c.verifier_ref:
                yield r.finding(f"automated criterion '{c.id}' has no verifier_ref", file=n, task=t.id, evidence={"criterion": c.id}, key=c.id)
