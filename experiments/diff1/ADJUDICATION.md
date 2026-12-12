# Experiment 1 adjudication: one labelling error

Added 2026-12-12. `labels.json`, `results/results.json` and the Experiment 1 report are unchanged.

## The error

The `mean` task was labelled `overly_strict` only. Its test compares `sum([0.1, 0.2, 0.3]) / 3` for exact equality with
`0.2`. On Python 3.12 that expression is `0.19999999999999998`, so the reference solution fails its own test. It is also
`broken_reference`. Harbor's oracle run scored the same task 0.

## Corrected metrics

One label added (15 to 16). Produced by `adjudicate.py` from the recorded results; nothing was re-run.

| System | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|
| Harbor lint | 1 | 0 | 15 | 1.00 | 0.06 |
| Harbor lint + oracle + nop | 4 | 1 | 12 | 0.80 | 0.25 |
| Existing static QC | 6 | 8 | 10 | 0.43 | 0.38 |
| Audit, confirmed | 10 | 0 | 6 | 1.00 | 0.63 |
| Audit, confirmed + heuristic | 11 | 0 | 5 | 1.00 | 0.69 |
| Audit without probes, confirmed | 8 | 0 | 8 | 1.00 | 0.50 |
| Audit without probes, all | 11 | 2 | 5 | 0.85 | 0.69 |
| Harbor + audit, confirmed | 12 | 1 | 4 | 0.92 | 0.75 |

This correction was made after seeing results, by the same single author who wrote the labels. It is **provisional**, and
a precision of 1.00 on 16 self-made defects says little about real benchmarks.
