"""Pre-delivery verifier audit of Harbor-layout task directories.

  python -m app.audit import  TASKS_DIR                       static compatibility check, executes nothing
  python -m app.audit run     TASKS_DIR --out DIR             batch audit (only allow-listed tasks execute)
  python -m app.audit reproduce DIR/report.json FINDING_ID    re-run a finding's evidence in the sandbox
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.audit.engine import IMAGE, Auditor, audit_task
from app.audit.harbor import load_task, tree_sha256
from app.audit.report import markdown
from app.core.config import get_settings

ALLOWLIST = Path(__file__).with_name("trusted_tasks.json")


def task_dirs(root: Path) -> list[Path]:
    if (root / "task.toml").is_file():
        return [root]
    return sorted(p for p in root.iterdir() if p.is_dir() and (p / "task.toml").is_file())


def block_reason(root: Path, allowlist: Path = ALLOWLIST) -> str | None:
    """Execution is allowed only for task trees whose hash is committed to the allowlist."""
    if not get_settings().exec_enabled:
        return "execution is disabled (EXEC_ENABLED=false)"
    if tree_sha256(root) not in {e["sha256"] for e in json.loads(allowlist.read_text("utf-8"))["tasks"]}:
        return "task is not on the trusted allowlist; third-party code is not executed"
    return None


def run_batch(root: Path, auditor: Auditor) -> dict:
    results = []
    for d in task_dirs(root):
        try:
            t = load_task(d)
            reason = block_reason(d)
            if t.blockers or reason:
                results.append({"task": t.name, "status": "not_executed", "blockers": t.blockers + ([reason] if reason else []),
                                "unmapped": t.unmapped, "findings": [], "stats": {}})
            else:
                results.append(audit_task(auditor, t))
        except Exception as e:  # noqa: BLE001 - one bad task must not sink the batch
            results.append({"task": d.name, "status": "error", "blockers": [f"{type(e).__name__}: {e}"], "unmapped": [], "findings": [], "stats": {}})
        print(f"{results[-1]['task']}: {results[-1]['status']}, {len(results[-1]['findings'])} finding(s)", file=sys.stderr)
    return {"format": "evalforge.audit-report/1", "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "tasks_dir": str(root.resolve()), "image": IMAGE, "probes_used": auditor.use_probes,
            "sandbox_jobs": auditor.jobs, "tasks": results}


def reproduce(report_path: Path, finding_id: str, auditor: Auditor, tasks_dir: Path | None = None) -> int:
    report = json.loads(report_path.read_text("utf-8"))
    finding = next((f for t in report["tasks"] for f in t["findings"] if f["id"] == finding_id), None)
    if finding is None:
        print("no such finding", file=sys.stderr)
        return 2
    root = Path(tasks_dir or report["tasks_dir"])
    root = root if root.name == finding["task"] else root / finding["task"]
    recorded = next(t for t in report["tasks"] if t["task"] == finding["task"])["sha256"]
    if tree_sha256(root) != recorded:
        print("task files changed since the audit; evidence does not apply", file=sys.stderr)
        return 2
    if reason := block_reason(root):
        print(reason, file=sys.stderr)
        return 2
    ev, t = finding["evidence"], load_task(root)
    checks = []
    if "witnesses" in ev:
        checks = [(w["variant"], auditor.execute(t, w["source"]), w["digest"]) for w in ev["witnesses"]]
    elif "runs" in ev:
        checks = [(f"seed {r['seed']}", auditor.execute(t, ev["source"], seed=r["seed"]), r["digest"]) for r in ev["runs"]]
    elif "digest" in ev:
        checks = [("reference", auditor.execute(t, ev["source"]), ev["digest"])]
    if not checks:
        print("static finding; nothing to execute")
        return 0
    ok = True
    for name, run, digest in checks:
        same = run.digest == digest
        ok &= same
        print(f"{name}: {run.outcome} {'matches' if same else 'DIFFERS FROM'} recorded digest")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.audit", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import")
    imp.add_argument("tasks_dir", type=Path)
    run = sub.add_parser("run")
    run.add_argument("tasks_dir", type=Path)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--no-probes", action="store_true")
    rep = sub.add_parser("reproduce")
    rep.add_argument("report", type=Path)
    rep.add_argument("finding_id")
    rep.add_argument("--tasks-dir", type=Path, help="where the tasks are now, if they moved since the audit")
    a = p.parse_args(argv)

    if a.cmd == "import":
        tasks = [load_task(d) for d in task_dirs(a.tasks_dir)]
        print(json.dumps({"tasks": len(tasks), "runnable": sum(t.runnable for t in tasks),
                          "detail": [{"task": t.name, "blockers": t.blockers, "unmapped": t.unmapped} for t in tasks]}, indent=1))
        return 0

    from app.execution.sandbox import DockerSandboxRunner
    runner = DockerSandboxRunner()
    if not runner.ping():
        print("Docker is not reachable", file=sys.stderr)
        return 2
    if a.cmd == "reproduce":
        return reproduce(a.report, a.finding_id, Auditor(runner), a.tasks_dir)
    report = run_batch(a.tasks_dir, Auditor(runner, use_probes=not a.no_probes))
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "report.json").write_text(json.dumps(report, indent=1), "utf-8")
    (a.out / "report.md").write_text(markdown(report), "utf-8")
    print(a.out / "report.md")
    return 1 if any(f["confidence"] == "confirmed" for t in report["tasks"] for f in t["findings"]) else 0


if __name__ == "__main__":
    sys.exit(main())
