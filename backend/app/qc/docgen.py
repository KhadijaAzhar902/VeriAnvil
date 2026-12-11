"""Generates docs/QC_RULES.md from the rule registry so the documentation cannot drift from the code.

    python -m app.qc.docgen > ../docs/QC_RULES.md
"""
from app.qc import verdict
from app.qc.engine import REGISTRY, ruleset_version

HEADER = """# QC rules and verdict policy

> Generated from the rule registry by `python -m app.qc.docgen`. Do not edit by hand (a test enforces this).

Ruleset version: `{rv}` · verdict policy: `{pv}`

## Confirmed vs heuristic

| Confidence | Meaning | Severity ceiling |
|---|---|---|
| **confirmed** | An objectively present condition (a file is missing, weights do not sum to 1, a manifest field has the wrong type, a policy such as exact pinning is violated). | critical |
| **heuristic** | A static pattern that usually, but not always, indicates a problem (e.g. a possible lookup-table solution). Needs human judgement; may be a false positive. | **high** (never critical) |

## Verdict policy (`{pv}`)

```
NO-GO   any confirmed finding with severity critical or high
REVIEW  otherwise, if any confirmed medium finding, any heuristic finding with severity medium or high,
        or the analysis was incomplete (a rule crashed, or a file was too large to analyse)
GO      otherwise
```

The verdict is a pure function of the findings, so the same package and ruleset always give the same verdict.
**GO does not mean the benchmark is correct.** QC is static: nothing is executed, so it cannot show that tasks are
solvable, tests are meaningful or the reference solution is right. Oracle validation (Phase 3) addresses that.
Heuristic findings alone can never produce NO-GO.

Every finding carries: stable rule id, severity, category, confidence, message, affected file (and task), structured
evidence, recommended remediation and a stable fingerprint (same condition => same fingerprint across runs/versions).

## Rule catalogue ({n} rules)

| Rule | Title | Category | Severity | Confidence |
|---|---|---|---|---|
"""


RUNTIME_HEADER = """
## Runtime validation rules ({n} rules, Phase 3)

Produced by sandboxed oracle validation, separate from the static ruleset above (the static ruleset version is unaffected).
The runtime verdict is **PASS / FAIL / INCONCLUSIVE** and is stored beside, never merged into, the static GO / REVIEW / NO-GO verdict.

```
per task   FAIL          oracle fails / times out / is OOM-killed / verifier errors / no tests; flaky oracle or control;
                         a negative control passes (weak verifier)
           INCONCLUSIVE  preflight or environment failure, unsupported config, or no valid rejected negative control
           PASS          oracle passes consistently across repeats AND at least one valid negative control is rejected
                         (for the expected reason), with no flakiness, environment failures or accepted controls
run        FAIL if any task FAIL; else INCONCLUSIVE if any task INCONCLUSIVE (or no tasks); else PASS
```

PASS shows that the reference solution and its verifier agree and that known-incorrect solutions are rejected. It is not a proof of correctness.
An environment failure is never counted as a successful negative control.

| Rule | Title | Category | Severity |
|---|---|---|---|
"""


def render() -> str:
    rv = ruleset_version()  # imports the rule modules, populating REGISTRY
    rules = sorted(REGISTRY.values(), key=lambda r: r.id)
    out = HEADER.format(rv=rv, pv=verdict.POLICY_VERSION, n=len(rules))
    for r in rules:
        out += f"| `{r.id}` | {r.title} | {r.category} | {r.severity} | {r.confidence} |\n"
    out += "\n## Details\n"
    for r in rules:
        out += f"\n### `{r.id}` — {r.title}\n\n{r.description}\n\n**Remediation:** {r.remediation}\n"
    from app.execution.rules import RUNTIME_RULES
    out += RUNTIME_HEADER.format(n=len(RUNTIME_RULES))
    for r in sorted(RUNTIME_RULES.values(), key=lambda r: r.id):
        out += f"| `{r.id}` | {r.title} | {r.category} | {r.severity} |\n"
    out += "\n### Runtime rule details\n"
    for r in sorted(RUNTIME_RULES.values(), key=lambda r: r.id):
        out += f"\n#### `{r.id}` — {r.title}\n\n{r.description}\n\n**Remediation:** {r.remediation}\n"
    return out


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    print(render(), end="")
