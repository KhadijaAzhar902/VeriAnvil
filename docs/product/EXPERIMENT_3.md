# Experiment 3: real-task feasibility (Terminal-Bench 4.0 vs 4.1)

Date: 2026-12-15. Evidence: `experiments/diff3/results/` (raw JSON, logs, `score.json`, `attempts.md`). Scripts: `experiments/diff3/`.
Nothing here is a competitive or commercial claim. Six task pairs is a feasibility sample, not a measurement of accuracy.

## Recommendation (superseded): see [EXPERIMENT_3B.md](EXPERIMENT_3B.md), which ends in STOP (option D) after adjudication and the probe run. The text below is the Experiment 3 decision as written at the time (PIVOT, conditional).

The acceptance criterion was at least five independently confirmed defects that the Harbor baseline misses. The measured number is **0 confirmed**.
Only 3 of 6 pairs produced a usable result, and 3 were inconclusive for infrastructure reasons. So this is neither a clean STOP nor a GO.
Before any larger study: fix the three infrastructure blockers below (about a day of work), adjudicate the 12 surviving candidates by hand, and re-run once.
If fewer than five real, baseline-missed defects appear, take option D (stop, or fold the checker into a general harness).

## Method

- Tasks: six public Terminal-Bench tasks (Apache-2.0, `harbor-framework/terminal-bench`), each as a pair: v4.0.0 (commit 452bf305) and v4.1.0 (commit 4070d6ce).
  Four have documented 4.1 verifier fixes (cargo-flight-dispatch, session-window-debug, wal-recovery-ordering, music-harmony). Two are controls with a largely unchanged verifier (photonic-waveguide-routing, production-planning).
- Independent judge: the same candidate is run through both the 4.0 and 4.1 verifier. If 4.0 accepts a candidate that should fail and 4.1 rejects it, the maintainers' repair confirms a 4.0 defect witness. If both accept, the case is unadjudicated and needs a person.
- Baseline: Harbor 0.28.0 oracle three times plus nop, per version. A baseline flag means the oracle fails or is flaky, or nop passes.
- VeriAnvil audit: up to 16 candidates per task (deleted or perturbed artifacts, Python mutants, valid alternatives, JSON and SQL changes), each judged in a fresh `--network none` container.
- Disclosure: I had read one-line 4.1 change-log entries before designing perturbations. Cargo was the development task; the others were held out. `run.py` did not change after the cargo run except the candidate cap.
- Execution: disposable QEMU VM, two phases (prep with internet and a firewall, sealed with no network at all). See [EXECUTION_SECURITY.md](EXECUTION_SECURITY.md).

## Results

| Task | Harbor baseline (4.0 / 4.1) | VeriAnvil audit | Status |
|---|---|---|---|
| cargo-flight-dispatch | oracle 1.0 x3, nop 0.0 / same. No flags | 16 candidates; 13 invalid tried; 4 accepted by both | usable |
| session-window-debug | oracle 1.0 x3, nop 0.0 / same. No flags | 16 candidates; 13 invalid tried; 6 accepted by both | usable |
| production-planning (control) | oracle 1.0 x3, nop 0.0 / same. No flags | 16 candidates, all data/SQL; 2 accepted by both | usable |
| wal-recovery-ordering | 4.0 complete (oracle 1.0 x3, nop 0.0). 4.1 oracle runs about 1380 s each | not run to completion | **inconclusive: time budget** |
| music-harmony | oracle 0.0 on both | no usable base | **inconclusive: sealed mode** |
| photonic-waveguide-routing (control) | 4.0 fine; 4.1 verifier cannot start | no usable 4.1 verdicts | **inconclusive: CPU model** |

Totals: 6 pairs selected, 3 usable, 3 inconclusive. Confirmed 4.0 defect witnesses: **0**. Alternatives wrongly rejected by either version: **0**. Harbor baseline flags on usable tasks: **0**.
Of the usable tasks, 12 invalid candidates were accepted by both verifiers (4 cargo, 6 session-window, 2 production-planning). They are **unadjudicated**: each could be a real verifier gap, an equivalent mutant, or a tool mistake. I did not adjudicate them and do not count them as findings.
For example, deleting `DESIGN.md` or `__init__.py` in session-window-debug is probably harmless to the task, so the checker likely over-counts there.

### Infrastructure failures (recorded as inconclusive, not benchmark defects)

1. **wal-recovery-ordering, time.** The v4.1 verifier takes about 23 minutes per Harbor run, so the 50-minute baseline budget ran out. An earlier attempt was also cut short when the QEMU process disappeared on the host (VM disk intact). Both attempts are in `results/attempts.md`; only the later one is used.
2. **music-harmony, sealed mode.** The oracle `solve.sh` runs `pip install music21==7.3.3` at solve time. With no network the install fails, the output file is never written, and the verifier correctly reports "no submission". This is a compatibility limit of sealed execution, not a task defect. Fix: pre-stage that dependency during prep.
3. **photonic-waveguide-routing, CPU.** The 4.1 verifier image's numpy needs x86-64-v2, which the default virtual CPU lacks, so no reward file exists (4 Harbor errors, 0 candidates judged). Fix: start QEMU with a CPU model that exposes it.
4. Earlier, in prep: 3 of 24 image builds failed once (a registry token fetch and two pip downloads), and all succeeded on retry. Network failures, not task defects.

### Compatibility

| Measure | Result |
|---|---|
| Images built | 24 of 24 (after 3 retries) |
| Verifier run in sealed mode | 3 of 6 pairs end to end |
| Harbor oracle reproducibility | 3 of 3 identical on all runs that completed |
| VeriAnvil audit per task | 530 to 940 s, 2 vCPU limit, 2 GB per container |
| Wall time, whole batch | about 7.5 h of VM time including the interruption |
| Cost | no paid infrastructure; host laptop only |

### Known-defect reproduction vs additional findings

- Known-defect reproduction: **none of the documented 4.1 fixes was reproduced** on the two usable documented tasks. The perturbations here (deletions, mutants, alternatives) do not target the fixes that the change logs describe, such as rerun handling, heading checks, totals, or accepting valid source text. Part of this is a coverage gap in the candidate generator, not a verdict about the benchmark.
- Additional findings: none confirmed. The 12 unadjudicated survivors are leads only.

## What this tells us

- The execution boundary works: sealed-mode isolation checks passed 10 of 10 twice, and nothing escaped to the host or network.
- The tool runs real Terminal-Bench tasks, which Experiment 2 could not do. That is the one clear gain.
- On this sample it adds no evidence of value over oracle plus nop. The baseline flagged nothing, and so did the audit, in the sense of confirmed defects.
- Real tasks are slow (up to 23 min per verifier run) and some need network at solve time, so cost and compatibility, not detection, are the main risks.

## Limits

Six pairs, same author for tooling and design, no human adjudication, a 16-candidate cap, one run of the audit per task (audit reproducibility was not measured; only Harbor oracle repeats were).

## If proceeding: predefined criteria for a larger held-out study

Fix the three blockers; adjudicate the 12 survivors; then require at least five independently confirmed defects missed by oracle plus nop, a false-alarm rate under 20 percent of adjudicated flags, and at least 80 percent of pairs running end to end. Otherwise stop.
