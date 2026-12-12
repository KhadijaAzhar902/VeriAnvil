"""Verifier audit: importer, variant generation, trust gate and engine verdict logic (no Docker)."""
import ast
import json
from pathlib import Path

import pytest

from app.audit import __main__ as cli
from app.audit import variants as V
from app.audit.engine import Auditor, audit_task
from app.audit.harbor import load_task, tree_sha256
from app.execution.spec import SandboxResult

CORPUS = Path(__file__).resolve().parents[2] / "experiments" / "diff1" / "tasks"
pytestmark = pytest.mark.skipif(not CORPUS.is_dir(), reason="experiment corpus not present")


def test_corpus_imports_and_matches_allowlist():
    allow = {e["task"]: e["sha256"] for e in json.loads(cli.ALLOWLIST.read_text("utf-8"))["tasks"]}
    dirs = cli.task_dirs(CORPUS)
    assert {d.name: tree_sha256(d) for d in dirs} == allow
    assert all(load_task(d).runnable for d in dirs)


def test_edited_task_is_not_executed(tmp_path):
    for p in (CORPUS / "clamp").rglob("*"):
        if p.is_file():
            q = tmp_path / "clamp" / p.relative_to(CORPUS / "clamp")
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_bytes(p.read_bytes())
    assert cli.block_reason(tmp_path / "clamp") is None
    (tmp_path / "clamp" / "solution" / "solution.py").write_text("import os\n")
    assert "allowlist" in cli.block_reason(tmp_path / "clamp")

    class NeverRun:
        def run(self, spec):  # pragma: no cover - must not be reached
            raise AssertionError("untrusted code reached the runner")

    report = cli.run_batch(tmp_path, Auditor(NeverRun()))
    assert report["tasks"][0]["status"] == "not_executed" and report["sandbox_jobs"] == 0


def test_shell_solution_is_reported_not_executed(tmp_path):
    (tmp_path / "solution").mkdir()
    (tmp_path / "solution" / "solve.sh").write_text("#!/bin/bash\ngit reset --hard\n")
    (tmp_path / "task.toml").write_text('schema_version = "1.1"\n')
    (tmp_path / "instruction.md").write_text("x")
    assert any("solve.sh" in b for b in load_task(tmp_path).blockers)


def test_heredoc_solution_is_imported(tmp_path):
    (tmp_path / "solution").mkdir()
    (tmp_path / "solution" / "solve.sh").write_text("#!/bin/bash\ncat > /app/s.py << 'EOF'\ndef f():\n    return 1\nEOF\n")
    t = load_task(tmp_path)
    assert t.solution_name == "s.py" and "return 1" in t.solution


def test_mutants_parse_differ_and_are_deterministic():
    src = 'def f(a, b):\n    """doc"""\n    if a < b and a:\n        return a + 1\n    raise ValueError("no")\n'
    ms = V.mutants(src)
    assert [m.source for m in ms] == [m.source for m in V.mutants(src)]
    assert len({m.source for m in ms}) == len(ms) > 8
    for m in ms:
        ast.parse(m.source)
    assert all("'doc'" in m.source or '"""doc"""' in m.source for m in ms)  # docstring untouched
    assert all("'no'" in m.source for m in ms if "raise ValueError" in m.source)  # message untouched


def test_alternatives_respect_the_instruction():
    src = 'def _h(x):\n    return x\n\n\ndef f(x):\n    if not x:\n        raise ValueError("empty input")\n    return _h(x)\n'
    ops = {v.operator: v for v in V.alternatives(src, "Return the list in any order.")}
    assert set(ops) == {"refactor", "exception-message", "result-order"}
    assert "_h_impl" in ops["refactor"].source and not ops["result-order"].by_construction
    quoted = {v.operator for v in V.alternatives(src, "Raise ValueError('empty input'). Keep _h.")}
    assert quoted == {"refactor"}
    assert "_h_impl" not in V.alternatives(src, "Keep the helper _h.")[0].source


class _Runner:
    """Stands in for the sandbox: every candidate passes, except the reference under odd hash seeds if `flaky`."""

    def __init__(self, flaky=False):
        self.flaky, self.n = flaky, 0

    def run(self, spec):
        self.n += 1
        outcome = "failed" if self.flaky and self.n % 2 == 0 else "passed"
        return SandboxResult(frame={"exit_code": 0, "pytest_exitstatus": 1 if outcome == "failed" else 0,
                                    "tests": [{"nodeid": "tests/t.py::t", "outcome": outcome}]}, exit_code=0)


def test_accept_everything_verifier_is_reported_and_unprobed_survivors_stay_heuristic():
    t = load_task(CORPUS / "clamp")
    out = audit_task(Auditor(_Runner(), use_probes=False), t)
    conf = {(f["defect"], f["confidence"]) for f in out["findings"]}
    assert conf == {("weak_verifier", "confirmed"), ("weak_verifier", "heuristic")}  # stubs vs unprobed mutants


def test_disagreeing_repeats_are_flaky():
    out = audit_task(Auditor(_Runner(flaky=True)), load_task(CORPUS / "clamp"))
    assert [f["defect"] for f in out["findings"]] == ["flaky"]
