import re

from app.qc.engine import QCContext, Rule, rule


@rule("EF-TASK-001", title="Task has no reference solution", category="completeness", severity="high", confidence="confirmed",
      description="Every task needs a reference solution so oracle validation can prove the task is solvable.",
      remediation="Add `reference_solution` pointing to a file in the package.")
def no_solution(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        if not t.spec.reference_solution:
            yield r.finding("no reference_solution declared", file="manifest.json", task=t.id)


@rule("EF-TASK-002", title="Task has no tests", category="completeness", severity="high", confidence="confirmed",
      description="pytest-type verification needs at least one test file.",
      remediation="Add test files to `tests`, or use a script/exact_match verifier with an entrypoint.")
def no_tests(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        v = t.spec.verifier
        if not t.spec.tests and (v is None or v.type == "pytest"):
            yield r.finding("no tests declared for a pytest-verified task", file="manifest.json", task=t.id)


@rule("EF-TASK-003", title="Task has no executable verifier", category="completeness", severity="high", confidence="confirmed",
      description="The platform must know how to decide pass/fail: a `verifier` block (script/exact_match need an entrypoint or command).",
      remediation="Add a `verifier` with `type` and, for non-pytest types, an `entrypoint` or `command`.")
def no_verifier(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        v = t.spec.verifier
        if v is None:
            yield r.finding("no verifier declared", file="manifest.json", task=t.id)
        elif v.type != "pytest" and not (v.entrypoint or v.command):
            yield r.finding(f"{v.type} verifier has neither entrypoint nor command", file="manifest.json", task=t.id)


@rule("EF-TASK-004", title="Task has no rubric", category="completeness", severity="medium", confidence="confirmed",
      description="Without a rubric the scoring criteria are undefined.", remediation="Add a rubric JSON file and reference it as `rubric`.")
def no_rubric(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        if not t.spec.rubric:
            yield r.finding("no rubric declared", file="manifest.json", task=t.id)


PLACEHOLDER = re.compile(r"\b(TODO|TBD|FIXME|lorem ipsum|placeholder|xxx+)\b", re.I)


@rule("EF-TASK-005", title="Instructions look incomplete", category="completeness", severity="medium", confidence="heuristic",
      description="Instructions that are very short or contain placeholder markers are probably unfinished.",
      remediation="Write complete, unambiguous instructions that state inputs, outputs and constraints.")
def weak_instructions(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        n = ctx.ref(t.spec.instructions)
        text = ctx.pkg.text(n) if n else None
        if text is None or not text.strip():
            continue  # missing/empty is reported by EF-REF-001 / EF-PKG-004
        m = PLACEHOLDER.search(text)
        if len(text.strip()) < 40 or m:
            yield r.finding("instructions are very short" if not m else f"placeholder marker '{m.group(0)}' in instructions",
                            file=n, task=t.id, evidence={"length": len(text.strip()), "marker": m.group(0) if m else None})


@rule("EF-TASK-006", title="No requirements declared", category="coverage", severity="info", confidence="heuristic",
      description="Without `requirements` entries, test-to-requirement coverage cannot be assessed.",
      remediation="List requirements (id + text) and annotate tests with `# covers: <id>`.")
def no_requirements(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        if not t.spec.requirements:
            yield r.finding("task declares no requirements; coverage indicators unavailable", file="manifest.json", task=t.id)


@rule("EF-ENG-001", title="QC rule crashed", category="engine", severity="medium", confidence="confirmed",
      description="A rule raised an unexpected exception; its results are missing, so the analysis is incomplete.",
      remediation="Report the rule id and package to the VeriAnvil maintainers; the verdict is held at REVIEW.")
def _eng1(ctx, r):
    return ()  # emitted by the engine


@rule("EF-ENG-002", title="File too large to analyse", category="engine", severity="medium", confidence="confirmed",
      description="Files above 1 MiB are not read by static rules, so they are unanalysed.",
      remediation="Split or shrink the file, or review it manually.")
def _eng2(ctx, r):
    return ()  # emitted by the engine
