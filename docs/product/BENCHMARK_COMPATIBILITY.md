# Public benchmark compatibility (static survey)

Date: 2026-12-12. Nothing from any benchmark was executed, built or installed. Python was only parsed, shell scripts only
pattern-matched. Only totals are committed; no benchmark content is in this repository.

Reproduce: [`experiments/diff2/survey.py`](../../experiments/diff2/survey.py) writes
[`survey.json`](../../experiments/diff2/survey.json) from local copies of the sources below.

**Measured** means counted from files. **Signal** means a text pattern matched, which suggests but does not prove a
property. **Estimate** means inferred.

## Short answer

* The current Python auditor can run **0 of 89** Terminal-Bench 2 tasks (measured with the real importer).
* The new shell-state auditor can also run **0 real tasks**. It works on VeriAnvil's synthetic fixtures only.
* Every Terminal-Bench 2 verifier installs or downloads something when it runs, so an offline sandbox cannot run them
  unchanged.
* Function-level datasets (HumanEval, MBPP, BigCodeBench) are the closest fit: Python references and Python tests. They
  would need a format adapter, and were not run.

## Sources and licences

Licences are as shown by the GitHub or Hugging Face API on 2026-12-12. This is not legal advice.

| Source | Version read | Declared licence | Used here |
|---|---|---|---|
| Terminal-Bench 2 | commit `2fd12b8` | Apache-2.0 | yes |
| Terminal-Bench 1 | commit `d28711d` | Apache-2.0 | yes |
| SWE-bench Verified | HF dataset, 500 rows | **dataset declares none** (SWE-bench code repo is MIT) | totals only |
| SWE-bench Pro | HF dataset, 642 rows | **dataset declares none** (`SWE-bench_Pro-os` repo is MIT) | totals only |
| HumanEval | HF dataset, 164 rows | MIT | yes |
| MBPP (test split) | HF dataset, 500 rows | CC-BY-4.0 | yes |
| BigCodeBench | v0.1.4, 1,140 rows | Apache-2.0 | yes |
| tau-bench | commit `59a200c` | MIT | yes |
| OSWorld | commit `10f830d` | Apache-2.0 | yes |
| Harbor registry index | `registry.json` | Apache-2.0 (Harbor repo) | index only |
| `harbor-datasets` task content | not read | **none** | no |

The "none declared" items should be cleared before any commercial use. Terminal-Bench files carry a canary string asking
that their content stay out of training data; another reason only totals are committed.

## Overlap: these are not independent samples

* 88 of 89 Terminal-Bench 2 task names also exist in Terminal-Bench 1.
* The Harbor registry has 51,625 task entries but 45,650 distinct `(repository, path)` pairs, and it includes the 89
  Terminal-Bench 2 tasks.
* SWE-bench Verified is a subset of the SWE-bench test split (2,294 tasks, not surveyed).

Do not add these rows together.

## Terminal-Bench

| Property | TB2 (89) | TB1 (241) |
|---|---|---|
| Reference solution present (measured) | 89 | 241 (233 `solution.sh`, 8 YAML) |
| Solution language | shell, 89 | shell, 233 |
| Verifier runner mentions pytest (signal) | 89 | 241 |
| Test files in Python (measured) | 89 | 238 |
| Verifier installs or downloads at test time (signal) | 89 | 240 |
| Dockerfile installs packages (signal) | 66 | 192 |
| Reference script needs network or packages (signal) | 32 | 92 |
| Reference script writes files with heredocs (signal) | 44 | 103 |
| Names a prebuilt image / allows internet (measured) | 89 / 89 | not a task field |
| Multi-service compose (signal, approximate) | 0 | 11 |
| GPU requested (measured) | 0 | not a task field |

Heredoc target languages in TB2 (tasks, signal): Python 37, C 8, R 3, JavaScript 2, Rust 2, C++ 1, shell 1, other 18.
So the *solutions* are shell scripts, but the *deliverables* are written in many languages.

### State-based or output-based?

Signals from verifier source. They are not exclusive unless marked.

| Signal | TB2 | TB1 |
|---|---|---|
| Reads files | 80 | 206 |
| Runs processes | 51 | 112 |
| Talks to a service | 9 | 24 |
| Inspects OS state (users, permissions, cron, `/proc`) | 10 | 25 |
| Uses absolute container paths | 85 | 213 |
| *Exclusive:* talks to a service | 9 | 24 |
| *Exclusive:* otherwise runs processes | 45 | 104 |
| *Exclusive:* otherwise reads files only | 32 | 95 |
| *Exclusive:* none of these | 3 | 18 |

**Estimate:** at most 53 TB2 and 132 TB1 tasks have no service dependency and a reference script that does not obviously
need the network. That is an upper bound on what a state-based auditor could handle *if* it could also use each task's
own image, which VeriAnvil cannot do today.

### Why the current tools cannot run TB2

| Reason | Tasks | Kind |
|---|---|---|
| `solve.sh` is not a single Python file write | 87 | measured (importer) |
| Tests use `/app` or `/tests` paths | 77 | measured (importer) |
| Verifier needs the network at test time | 89 | signal |
| Task needs its own image; VeriAnvil builds none | 89 | by design |

## Function-level datasets

| Property (measured) | HumanEval | MBPP test | BigCodeBench |
|---|---|---|---|
| Tasks | 164 | 500 | 1,140 |
| Reference and tests parse as Python | 164 | 500 | 1,140 |
| Imports standard library only | 164 | 500 | 300 |
| Test style | `check()` asserts | asserts | `unittest` (198 use mocks) |

BigCodeBench's main third-party needs: pandas 474, NumPy 419, Matplotlib 360, scikit-learn 152, SciPy 85. The runtime
image has none of them.

These are output-based. **Estimate:** a format adapter would let the Python auditor run up to 964 of them (the
standard-library ones). Whether it finds anything is unknown because none were run.

## SWE-bench family

| Property (measured) | Verified | Pro |
|---|---|---|
| Tasks / repositories | 500 / 12 | 642 / 11 |
| Largest repository | django, 231 | ansible and openlibrary, 82 each |
| Repository language | Python | Go 256, Python 237, JS 145, TS 4 |
| Reference patch changes 1 / 2-3 / 4+ files | 429 / 61 / 10 | 92 / 215 / 335 |
| Reference solution | patch, all 500 | patch, all 642 |

The verifier is a project's own test suite run in a per-repository environment. Compatibility today: **none**. Auditing
it needs a repository checkout and a built environment for each task, which is the most expensive path here.

## State-scored agent benchmarks

* **tau-bench:** 692 distinct task instructions across its files (retail test 115, dev 20, train 500; airline test 50).
  Scored from database state after tool calls. No shell, no files; it would need its own adapter.
* **OSWorld:** 368 example tasks in 10 domains (Windows examples not counted), 123 distinct evaluator functions, 43 kinds
  of result getter, 51 tasks combining several evaluators. 257 read a file from a virtual machine. Needs a desktop VM.

## Not surveyed

Later Terminal-Bench releases: a [2.0 audit paper](https://arxiv.org/abs/2611.08417) describes a repaired 2.1, and a
[vendor post](https://snorkel.ai/blog/terminal-bench-4-1-hardens-the-verifiers-behind-the-scores/) describes 4.0 and 4.1
with 66 tasks. Neither was read here, so the TB numbers above may not reflect the current benchmark.

Also not surveyed: SWE-bench full, SWE-bench-Live, SWE-Gym, AppWorld, LiveCodeBench (licence unclear), Aider polyglot and SWE-Lancer (no
licence found), and the content of most Harbor registry datasets.

## Measured compatibility: Terminal-Bench 4.0 / 4.1 (Experiment 3, 2026-12-15)

Source: `harbor-framework/terminal-bench`, Apache-2.0. v4.0.0 commit 452bf305, v4.1.0 commit 4070d6ce. Harbor 0.28.0. Images built per task from the task Dockerfiles inside a disposable VM.

| Task | Images | Sealed run | Harbor oracle/nop | VeriAnvil audit | Blocker |
|---|---|---|---|---|---|
| cargo-flight-dispatch | built | yes | ok | ran | none |
| session-window-debug | built | yes | ok | ran | none |
| production-planning | built | yes | ok | ran | none |
| wal-recovery-ordering | built | partly | 4.0 ok, 4.1 too slow | no | verifier about 23 min per run |
| music-harmony | built | no | oracle fails | no | solve.sh needs network (`pip install`) |
| photonic-waveguide-routing | built | 4.0 only | 4.1 verifier cannot start | no | VM CPU lacks x86-64-v2 |

Verdict: separate-verifier Terminal-Bench tasks are runnable with Harbor in a sealed VM when images are pre-built and dependencies are staged. 3 of 6 ran end to end; the other 3 are infrastructure-inconclusive, not defects.
