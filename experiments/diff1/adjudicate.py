"""Re-score Experiment 1 after one labelling error found by reviewing ground truth. Reads results.json and labels.json
and writes results/adjudicated.json; the original files are not changed.

The error: `mean` was labelled only overly_strict. On Python 3.12, sum([0.1, 0.2, 0.3]) / 3 is
0.19999999999999998, so the reference solution also fails its own exact-equality test: broken_reference.
"""
import json
from pathlib import Path

HERE = Path(__file__).parent
ADDED = "mean:broken_reference"

assert sum([0.1, 0.2, 0.3]) / 3 != 0.2, "this Python does not reproduce the failure; do not adjudicate with it"
results = json.loads((HERE / "results" / "results.json").read_text("utf-8"))
scores = {}
for name, s in results["scores"].items():
    reported = ADDED in s["false_positives"]
    tp, fp = s["tp"] + reported, s["fp"] - reported
    fn = s["fn"] + (not reported)
    scores[name] = {"tp": tp, "fp": fp, "fn": fn, "precision": round(tp / (tp + fp), 3), "recall": round(tp / (tp + fn), 3)}
out = {"status": "post-hoc adjudication by the same single author; PROVISIONAL", "added_labels": [ADDED],
       "defect_labels": results["defect_labels"] + 1, "scores": scores}
(HERE / "results" / "adjudicated.json").write_text(json.dumps(out, indent=1) + "\n", "utf-8", newline="\n")
for name, s in scores.items():
    print(f"{name}: tp={s['tp']} fp={s['fp']} fn={s['fn']} P={s['precision']} R={s['recall']}")
