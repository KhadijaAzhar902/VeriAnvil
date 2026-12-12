"""Unit tests for the state-based auditor. No container is started."""
import pytest

from app.audit import state as S
from app.execution.sandbox import build_container_config
from app.execution.spec import JobSpec


def _task(instruction):
    return S.StateTask(name="t", root=None, instruction=instruction, solve="true\n", seed={"old.log": b"x\n"})


def _file(sha, text="a\n"):
    return {"type": "file", "mode": "0o644", "sha": sha, "text": text}


def test_steps_keeps_heredocs_and_blocks_whole():
    script = "#!/bin/bash\nset -e\ncat > a <<'END'\nx\ny\nEND\nfor i in 1 2; do\n  echo $i\ndone\necho a && \\\n  echo b\n"
    assert S.steps(script) == ["set -e", "cat > a <<'END'\nx\ny\nEND", "for i in 1 2; do\n  echo $i\ndone",
                               "echo a && \\\n  echo b"]


def test_collateral_checks_only_when_the_task_asks_to_preserve():
    before = {"keep.cfg": _file("k")}
    quiet = S.state_scenarios(_task("Write `out.txt`."), before, {**before, "out.txt": _file("o")})
    strict = S.state_scenarios(_task("Write `out.txt`. Leave every other file unchanged."), before,
                               {**before, "out.txt": _file("o")})
    assert not [s for s, _, _ in quiet if s.id.endswith("keep.cfg")]
    assert [s.id for s, _, _ in strict if s.id.endswith("keep.cfg")] == ["delete:keep.cfg", "append_line:keep.cfg"]


def test_unnamed_outputs_are_only_heuristic():
    plan = S.state_scenarios(_task("Do the thing."), {}, {"scratch.txt": _file("s")})
    assert {c for _, expect, c in plan if expect == "fail"} == {"heuristic"}


def test_removed_files_are_restored_when_removal_was_required():
    plan = S.state_scenarios(_task("Delete `old.log`."), {"old.log": _file("x")}, {})
    assert [(s.perturb, expect) for s, expect, _ in plan] == [([["restore", "old.log"]], "fail")]


def test_only_known_scratch_directories_can_be_mounted():
    spec = JobSpec("j", "i", 5, 128, 1.0, 32, 8, 1024, scratch_dirs=("/app",))
    assert set(build_container_config(spec)["tmpfs"]) == {"/app", "/work", "/tmp"}
    spec.scratch_dirs = ("/etc",)
    with pytest.raises(ValueError):
        build_container_config(spec)
