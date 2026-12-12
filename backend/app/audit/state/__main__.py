"""python -m app.audit.state TASKS_DIR --out report.json   (only allow-listed task trees execute)"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from app.audit.__main__ import block_reason, task_dirs
from app.audit.state import audit, load
from app.execution.sandbox import DockerSandboxRunner

ALLOWLIST = Path(__file__).with_name("trusted_tasks.json")


def run_batch(root: Path, runner) -> dict:
    results, started = [], time.monotonic()
    for d in task_dirs(root):
        try:
            t = load(d)
            reason = block_reason(d, ALLOWLIST)
            if t.blockers or reason:
                results.append({"task": t.name, "status": "not_executed", "blockers": t.blockers + ([reason] if reason else []),
                                "findings": [], "jobs": 0, "inconclusive": []})
            else:
                results.append(audit(runner, t))
        except Exception as e:  # noqa: BLE001 - one bad task must not sink the batch
            results.append({"task": d.name, "status": "error", "blockers": [f"{type(e).__name__}: {e}"], "findings": [],
                            "jobs": 0, "inconclusive": []})
        print(f"{results[-1]['task']}: {results[-1]['status']}, {len(results[-1]['findings'])} finding(s)", file=sys.stderr)
    return {"format": "evalforge.state-audit-report/1", "wall_seconds": round(time.monotonic() - started), "tasks": results}


def main() -> int:
    ap = argparse.ArgumentParser(prog="app.audit.state", description=__doc__)
    ap.add_argument("tasks_dir", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    report = run_batch(args.tasks_dir, DockerSandboxRunner())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1) + "\n", "utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
