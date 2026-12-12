"""Experiment 1: score every system against the provisional labels. Run from the repo root with the backend venv:

  python experiments/diff1/run_experiment.py --harbor-jobs <dir with lint.json, oracle/, nop/> [--repeats 3]

Scoring unit is (task, defect class). Nothing here edits labels.
"""
from __future__ import annotations

import argparse
import io
import json
import platform
import sys
import tempfile
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))

from app.audit.__main__ import run_batch, task_dirs  # noqa: E402
from app.audit.engine import Auditor  # noqa: E402
from app.audit.harbor import load_task, to_evalforge_package  # noqa: E402
from app.execution.sandbox import DockerSandboxRunner  # noqa: E402
from app.ingest.package import PackageView  # noqa: E402
from app.qc.engine import QCContext, run_rules  # noqa: E402

# Static QC rule -> defect class. Rules not listed describe packaging problems outside the labelled classes.
STATIC_CLASS = {"EF-VER": "weak_verifier", "EF-COV-001": "weak_verifier", "EF-DEP": "environment"}
LINT_CLASS = {"unpinned-python-dependency": "environment", "verifier-runtime-install": "environment",
              "verifier-network-download": "environment"}


def static_qc(tasks) -> tuple[list[dict], float]:
    _, files = to_evalforge_package(tasks)
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "pkg.zip"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, data in files.items():
                z.writestr(name, data)
        path.write_bytes(buf.getvalue())
        with PackageView(path) as pkg:
            drafts, errors = run_rules(QCContext(pkg, json.loads(pkg.read("manifest.json"))))
    if errors:
        raise RuntimeError(errors)
    out = [{"task": d.task, "rule": d.rule_id, "confidence": d.confidence, "severity": d.severity, "message": d.message,
            "class": next((c for prefix, c in STATIC_CLASS.items() if d.rule_id.startswith(prefix)), None)} for d in drafts]
    return out, time.monotonic() - started


def harbor_rewards(job_dir: Path) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for f in job_dir.rglob("result.json"):
        data = json.loads(f.read_text("utf-8"))
        if "task_name" not in data:
            continue
        rewards = ((data.get("verifier_result") or {}).get("rewards") or {})
        out[data["task_name"].split("/")[-1]] = rewards.get("reward")
    return out


def score(predicted: set[tuple[str, str]], labels: dict[str, list[str]]) -> dict:
    truth = {(t, c) for t, cs in labels.items() for c in cs}
    tp, fp, fn = predicted & truth, predicted - truth, truth - predicted
    clean = {t for t, cs in labels.items() if not cs}
    return {"tp": len(tp), "fp": len(fp), "fn": len(fn),
            "precision": round(len(tp) / len(predicted), 3) if predicted else None,
            "recall": round(len(tp) / len(truth), 3),
            "clean_tasks_flagged": sorted({t for t, _ in predicted} & clean),
            "false_positives": sorted(f"{t}:{c}" for t, c in fp), "missed": sorted(f"{t}:{c}" for t, c in fn)}


def audit_keys(report: dict, confirmed_only: bool) -> set[tuple[str, str]]:
    return {(f["task"], "weak_verifier" if f["defect"] == "untraced_requirement" else f["defect"])
            for t in report["tasks"] for f in t["findings"] if not confirmed_only or f["confidence"] == "confirmed"}


def signature(report: dict) -> list:
    return sorted((f["task"], f["defect"], f["confidence"],
                   tuple((w["variant"], w["digest"]) for w in f["evidence"].get("witnesses", [])),
                   tuple(r["digest"] for r in f["evidence"].get("runs", [])))
                  for t in report["tasks"] for f in t["findings"])


def execute(repeats: int):
    runner = DockerSandboxRunner()
    runs, timings = [], []
    for _ in range(repeats):
        started = time.monotonic()
        runs.append(run_batch(HERE / "tasks", Auditor(runner)))
        timings.append(round(time.monotonic() - started, 1))
    started = time.monotonic()
    no_probe = run_batch(HERE / "tasks", Auditor(runner, use_probes=False))
    return runs, timings, no_probe, round(time.monotonic() - started, 1)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--harbor-jobs", type=Path)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--rescore", action="store_true", help="reuse results/raw_runs.json, execute nothing")
    a = p.parse_args()
    labels = {t: v["defects"] for t, v in json.loads((HERE / "labels.json").read_text("utf-8"))["tasks"].items()}
    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    raw_file = out_dir / "raw_runs.json"
    if a.rescore:
        raw = json.loads(raw_file.read_text("utf-8"))
        runs, timings, no_probe, no_probe_s = raw["runs"], raw["timings"], raw["no_probe"], raw["no_probe_s"]
        a.repeats = len(runs)
    else:
        runs, timings, no_probe, no_probe_s = execute(a.repeats)
        raw_file.write_text(json.dumps({"runs": runs, "timings": timings, "no_probe": no_probe, "no_probe_s": no_probe_s}), "utf-8")

    static, static_s = static_qc([load_task(d) for d in task_dirs(HERE / "tasks")])

    systems: dict[str, set] = {
        "evalforge_static_qc (existing Phase 2)": {(f["task"], f["class"]) for f in static if f["class"]},
        "evalforge_audit_confirmed": audit_keys(runs[0], True),
        "evalforge_audit_all": audit_keys(runs[0], False),
        "evalforge_audit_no_probes_confirmed": audit_keys(no_probe, True),
        "evalforge_audit_no_probes_all": audit_keys(no_probe, False),
    }
    harbor_raw = None
    if a.harbor_jobs:
        lint = json.loads((a.harbor_jobs / "lint.json").read_text("utf-8"))
        oracle, nop = harbor_rewards(a.harbor_jobs / "oracle"), harbor_rewards(a.harbor_jobs / "nop")
        if set(oracle) != set(labels) or set(nop) != set(labels):
            raise SystemExit(f"Harbor results incomplete: oracle={len(oracle)} nop={len(nop)} of {len(labels)}")
        if any(v is None for v in [*oracle.values(), *nop.values()]):
            raise SystemExit(f"Harbor trials without a reward: oracle={[k for k, v in oracle.items() if v is None]} nop={[k for k, v in nop.items() if v is None]}")
        lint_keys = {(f["task"], LINT_CLASS[f["rule"]]) for f in lint if f["rule"] in LINT_CLASS}
        run_keys = {(t, "broken_reference") for t, r in oracle.items() if r != 1} | {(t, "weak_verifier") for t, r in nop.items() if r != 0}
        systems["harbor_lint"] = lint_keys
        systems["harbor_lint+oracle+nop"] = lint_keys | run_keys
        systems["harbor+evalforge_audit_confirmed"] = lint_keys | run_keys | systems["evalforge_audit_confirmed"]
        harbor_raw = {"lint": lint, "oracle_reward": oracle, "nop_reward": nop}

    scores = {name: score(keys, labels) for name, keys in systems.items()}
    incremental = None
    if harbor_raw:
        truth = {(t, c) for t, cs in labels.items() for c in cs}
        base = systems["harbor_lint+oracle+nop"] & truth
        ours = systems["evalforge_audit_confirmed"] & truth
        incremental = {"only_evalforge": sorted(map(":".join, ours - base)), "only_baseline": sorted(map(":".join, base - ours)),
                       "both": sorted(map(":".join, ours & base)), "neither": sorted(map(":".join, truth - ours - base))}

    sigs = [signature(r) for r in runs]
    stats = [t["stats"] for t in runs[0]["tasks"]]
    result = {
        "generated_at": runs[0]["generated_at"], "labels_status": "provisional",
        "host": {"platform": platform.platform(), "python": platform.python_version()},
        "tasks": len(labels), "defect_labels": sum(map(len, labels.values())), "scores": scores, "incremental": incremental,
        "reproducibility": {"runs": a.repeats, "identical_findings_and_digests": all(s == sigs[0] for s in sigs),
                            "findings_per_run": [len(s) for s in sigs]},
        "cost": {"audit_wall_s_per_run": timings, "audit_no_probes_wall_s": no_probe_s, "static_qc_s": round(static_s, 2),
                 "sandbox_jobs_per_run": runs[0]["sandbox_jobs"], "sandbox_job_seconds_per_run": round(sum(s.get("job_ms", 0) for s in stats) / 1000, 1),
                 "parallel": 4, "cpus_per_job": 1, "paid_api_calls": 0},
        "mutation": {k: sum(s.get(k, 0) for s in stats) for k in
                     ("mutants", "mutants_survived", "survivors_behaviour_differs", "survivors_no_observed_difference",
                      "alternatives", "alternatives_rejected", "alternatives_discarded")},
        "static_findings": static, "harbor": harbor_raw,
    }
    (out_dir / "results.json").write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    (out_dir / "audit_report.json").write_text(json.dumps(runs[0], indent=1) + "\n", "utf-8")
    from app.audit.report import markdown
    (out_dir / "audit_report.md").write_text(markdown(runs[0]), "utf-8")
    print(json.dumps({k: result[k] for k in ("scores", "incremental", "reproducibility", "cost", "mutation")}, indent=1))


if __name__ == "__main__":
    main()
