"""Score a state-audit report against labels, per (task, defect) pair.  python score.py report.json labels.json

"oracle_and_nop" is derived from the same runs (reference passes, doing nothing fails). It stands in for the simplest
automated check; it is not a run of Harbor or of any other tool.
"""
import json
import sys


def score(predicted: set, truth: set) -> dict:
    tp, fp, fn = len(predicted & truth), len(predicted - truth), len(truth - predicted)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(tp / (tp + fp), 2) if tp + fp else None,
            "recall": round(tp / (tp + fn), 2) if tp + fn else None,
            "false_positives": sorted("/".join(x) for x in predicted - truth),
            "missed": sorted("/".join(x) for x in truth - predicted)}


def main(report_path: str, labels_path: str) -> None:
    with open(report_path, encoding="utf-8") as fh:
        report = json.load(fh)
    with open(labels_path, encoding="utf-8") as fh:
        truth = {(t["task"], d) for t in json.load(fh)["tasks"] for d in t["defects"]}
    confirmed, every, baseline = set(), set(), set()
    for t in report["tasks"]:
        for f in t["findings"]:
            every.add((t["task"], f["defect"]))
            if f["confidence"] == "confirmed":
                confirmed.add((t["task"], f["defect"]))
        o = t.get("oracle_and_nop")
        if o:
            if o["nop_passes"]:
                baseline.add((t["task"], "weak_verifier"))
            if o["reference_passes"] == 0:
                baseline.add((t["task"], "broken_reference"))
            elif o["reference_passes"] < o["of"]:
                baseline.add((t["task"], "flaky"))
    print(json.dumps({"labelled_defects": len(truth), "tasks": len(report["tasks"]),
                      "jobs": sum(t["jobs"] for t in report["tasks"]), "wall_seconds": report["wall_seconds"],
                      "inconclusive": [f"{t['task']}: {i['scenario']}: {i['reason']}" for t in report["tasks"] for i in t["inconclusive"]],
                      "oracle_and_nop (5 oracle repeats)": score(baseline, truth),
                      "state_audit_confirmed": score(confirmed, truth),
                      "state_audit_confirmed_and_heuristic": score(every, truth)}, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:3])
