"""Totals for Experiment 3. Rules written before any verdict existed.  python -I score.py results/

A candidate expected to fail that a verifier accepts is a FLAG against that verifier.
  confirmed       4.0 accepts it and 4.1 rejects it: the maintainers' repaired verifier agrees it should not pass
  unadjudicated   both accept it: a real gap, an equivalent change, or a tool mistake; needs a person
A candidate expected to pass that only one verifier rejects is a strictness flag against that verifier.
The nine-task "pairs" are not independent samples: each is the same task with two verifiers.
"""
import json
import sys
from collections import Counter
from pathlib import Path

DOCUMENTED = ("cargo-flight-dispatch", "session-window-debug", "wal-recovery-ordering", "music-harmony")
CONTROLS = ("photonic-waveguide-routing", "production-planning")


def main(results: Path) -> None:
    raw = json.loads((results / "baseline.json").read_text("utf-8"))
    # interrupted attempts stay in baseline.json and attempts.md; scoring uses the latest row per run key
    baseline = list({(r["task"], r["version"], r["agent"], r["attempt"]): r for r in raw}.values())
    tasks: dict = {}
    for name in (*DOCUMENTED, *CONTROLS):
        row: dict = {"group": "documented fix" if name in DOCUMENTED else "control"}
        for v in ("v40", "v41"):
            runs = [r for r in baseline if r["task"] == name and r["version"] == v]
            oracle = [r["reward"] for r in runs if r["agent"] == "oracle"]
            nop = [r["reward"] for r in runs if r["agent"] == "nop"]
            row[f"harbor_{v}"] = {"oracle": oracle, "nop": nop, "errors": sum(bool(r["error"]) for r in runs),
                                  "seconds": sum(r["seconds"] for r in runs),
                                  "baseline_flags": [f for f, hit in (("oracle_fails", bool(oracle) and all(x == 0 for x in oracle)),
                                                                      ("oracle_flaky", len(set(oracle)) > 1 and None not in oracle),
                                                                      ("nop_passes", any(x and x >= 1 for x in nop))) if hit]}
        path = results / f"stress-{name}.json"
        if path.exists():
            s = json.loads(path.read_text("utf-8"))
            if "candidates" not in s:  # budget marker written by batch.sh
                row["stress"] = {"inconclusive": s.get("inconclusive", "no candidates")}
                tasks[name] = row
                continue
            n: Counter = Counter()
            confirmed, open_41, strict = [], [], []
            for c in s["candidates"]:
                a, b = c["v40"]["accepted"], c["v41"]["accepted"]
                n[c["kind"]] += 1
                if a is None or b is None:
                    n["inconclusive"] += 1
                elif c["expected"] == "fail":
                    n["invalid_tried"] += 1
                    n["flag_v40"] += a
                    n["flag_v41"] += b
                    if a and not b:
                        confirmed.append(c["id"])
                    if b:
                        open_41.append(c["id"])
                    if b and not a:
                        n["rejected_by_v40_only"] += 1
                else:
                    n["valid_tried"] += 1
                    if not (a and b):
                        strict.append({"id": c["id"], "v40": a, "v41": b})
            row["stress"] = {"base": s["base"], "counts": dict(n), "confirmed_v40_defect_witnesses": confirmed,
                             "accepted_by_v41_unadjudicated": open_41, "strictness": strict, "seconds": s.get("seconds"),
                             "controls": {k: {v: x[v]["accepted"] for v in ("v40", "v41")} for k, x in s["controls"].items()},
                             "errors": s["errors"]}
        tasks[name] = row
    done = [t for t in tasks.values() if "stress" in t and "base" in t["stress"]]
    summary = {
        "tasks_selected": len(tasks),
        "tasks_with_a_usable_base": sum(t["stress"]["base"] is not None for t in done),
        "documented_tasks_with_a_confirmed_witness": sorted(
            k for k, t in tasks.items() if k in DOCUMENTED and t.get("stress", {}).get("confirmed_v40_defect_witnesses")),
        "confirmed_witnesses": sum(len(t["stress"]["confirmed_v40_defect_witnesses"]) for t in done),
        "harbor_baseline_flags": {k: {v: t[f"harbor_{v}"]["baseline_flags"] for v in ("v40", "v41")} for k, t in tasks.items()},
    }
    print(json.dumps({"summary": summary, "tasks": tasks}, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
