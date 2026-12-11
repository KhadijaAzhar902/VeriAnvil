"""Runtime rule catalogue (separate from the static REGISTRY so the static ruleset version is unaffected)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RuntimeRuleMeta:
    id: str
    title: str
    severity: str
    category: str
    description: str
    remediation: str


_R = [
    ("EF-RUN-001", "Reference solution fails its tests", "critical", "runtime", "The oracle run executed the tests against the reference solution and at least one failed.", "Fix the reference solution or the incorrect test."),
    ("EF-RUN-002", "Oracle run timed out", "high", "runtime", "The oracle exceeded the task timeout.", "Make the solution/tests faster or raise the declared timeout within the platform maximum."),
    ("EF-RUN-003", "Oracle run exceeded memory limit", "high", "runtime", "The oracle was OOM-killed.", "Reduce memory use or declare a larger limit within the platform maximum."),
    ("EF-RUN-004", "Verifier error", "high", "runtime", "Test collection or a fixture/import failed with the reference solution, so no verdict about behaviour is possible.", "Fix the import/collection error in the tests."),
    ("EF-RUN-005", "Flaky / non-deterministic result", "high", "runtime", "Repeated runs produced different results.", "Remove time, randomness, ordering or environment dependence from the tests."),
    ("EF-RUN-006", "Negative control accepted (weak verifier)", "critical", "runtime", "A known-incorrect solution passed every test.", "Add tests that detect the defect in the control."),
    ("EF-RUN-007", "Invalid negative control", "medium", "runtime", "The control failed by timeout, crash, or verifier error instead of by wrong behaviour.", "Make the control a syntactically valid, terminating but incorrect solution."),
    ("EF-RUN-008", "Negative control failed for an unexpected reason", "medium", "runtime", "The control failed, but none of its declared expected_failures tests failed.", "Align expected_failures with the tests that should catch the defect."),
    ("EF-RUN-009", "No negative controls declared", "low", "runtime", "Verifier strength cannot be measured without incorrect solutions.", "Declare negative_controls in the manifest."),
    ("EF-RUN-010", "Environment or infrastructure failure", "medium", "infrastructure", "The sandbox could not produce a package-attributable result (daemon, image, harness, or killed).", "Check execution infrastructure and re-run; this is not a verdict on the package."),
    ("EF-RUN-011", "Unsupported runtime configuration", "medium", "infrastructure", "Declared image, dependencies or limits cannot be satisfied by the trusted offline runtime.", "Use a supported python:3.12 image, preinstalled pinned dependencies and limits within platform maximums."),
    ("EF-RUN-012", "Oracle tests partially skipped", "low", "runtime", "Some tests were skipped on the oracle run and verified nothing.", "Remove skips or make them conditional on nothing."),
    ("EF-RUN-013", "No tests executed", "high", "runtime", "Test execution ran but no tests were collected.", "Check the declared test paths and test function names."),
    ("EF-RUN-014", "Negative control identical to oracle", "high", "runtime", "The control produced exactly the oracle's results, so it does not exercise the verifier.", "Provide a control that differs in behaviour."),
]
RUNTIME_RULES = {r[0]: RuntimeRuleMeta(*r) for r in _R}
