"""Writes the Experiment 2 shell-task fixtures in Harbor task layout, plus their labels.

    python build_fixtures.py heldout      # reads heldout_tasks.py, writes tasks/heldout and labels_heldout.json
    python build_fixtures.py dev          # likewise for the development set

Every task is original and synthetic. Labels are single-author with no second reviewer: PROVISIONAL.
`environment/seed/` holds the files the task starts with. The verifier body is `tests/checks.sh`; `tests/test.sh`
only turns its exit status into the Harbor reward file.
"""
from __future__ import annotations

import json
import runpy
import sys
import textwrap
from pathlib import Path

HERE = Path(__file__).parent
TEST_SH = ("#!/bin/bash\nmkdir -p /logs/verifier\nif bash -euo pipefail /tests/checks.sh; then\n"
           "  echo 1 > /logs/verifier/reward.txt\nelse\n  echo 0 > /logs/verifier/reward.txt\nfi\n")
DOCKERFILE = "FROM python:3.12.7-slim\nWORKDIR /app\nCOPY seed/ /app/\n"
TOML = ('schema_version = "1.1"\n[task]\nname = "evalforge-synthetic/{name}"\n[verifier]\ntimeout_sec = 30.0\n'
        '[agent]\ntimeout_sec = 120.0\n[environment]\nbuild_timeout_sec = 300.0\ncpus = 1\nmemory_mb = 512\n')


def put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, "utf-8", newline="\n")


def main(split: str) -> None:
    labels = []
    for t in runpy.run_path(str(HERE / f"{split}_tasks.py"))["TASKS"]:
        d = HERE / "tasks" / split / t["name"]
        put(d / "instruction.md", textwrap.dedent(t["instruction"]).strip() + "\n")
        put(d / "task.toml", TOML.format(name=t["name"]))
        put(d / "environment" / "Dockerfile", DOCKERFILE)
        for rel, text in t["seed"].items():
            put(d / "environment" / "seed" / rel, text)
        put(d / "solution" / "solve.sh", "#!/bin/bash\nset -e\ncd /app\n" + textwrap.dedent(t["solve"]).strip() + "\n")
        put(d / "tests" / "test.sh", TEST_SH)
        put(d / "tests" / "checks.sh", textwrap.dedent(t["checks"]).strip() + "\n")
        if t.get("requirements"):
            put(d / "audit.json", json.dumps({"requirements": t["requirements"]}, indent=1) + "\n")
        labels.append({"task": t["name"], "defects": t["labels"], "note": t["note"]})
    put(HERE / f"labels_{split}.json", json.dumps(
        {"status": "PROVISIONAL: single author, no second reviewer", "tasks": labels}, indent=1) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
