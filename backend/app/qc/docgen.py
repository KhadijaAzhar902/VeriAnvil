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


def render() -> str:
    rv = ruleset_version()  # imports the rule modules, populating REGISTRY
    rules = sorted(REGISTRY.values(), key=lambda r: r.id)
    out = HEADER.format(rv=rv, pv=verdict.POLICY_VERSION, n=len(rules))
    for r in rules:
        out += f"| `{r.id}` | {r.title} | {r.category} | {r.severity} | {r.confidence} |\n"
    out += "\n## Details\n"
    for r in rules:
        out += f"\n### `{r.id}` — {r.title}\n\n{r.description}\n\n**Remediation:** {r.remediation}\n"
    return out


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    print(render(), end="")
