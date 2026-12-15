# Experimental validation plan

> **Context:** a research note written during an early commercial-validation phase. Statements about competitors and markets reflect sources read at the time and are not product claims. The project is now open source; see [PROJECT_CLOSURE.md](PROJECT_CLOSURE.md) for what the experiments did and did not show.

Date: 2026-12-12. Purpose: decide, with measurements, whether execution-backed verifier auditing adds value beyond existing tools. **No experiment below has been run.** All thresholds are proposed starting points, set before seeing results; change them only with a recorded reason.

## 1. Rules of engagement

* Original synthetic fixtures built by us; plus public benchmarks **only if the licence permits** (check each licence before download and record it; I have not verified licences for SWE-bench, ScienceAgentBench, BIXBench, AppWorld, tau-bench etc.; Terminal-Bench and Harbor are Apache-2.0 per their GitHub pages).
* No confidential former-employer material. No company contact, surveys or user interviews in this phase.
* **No billable API calls without explicit approval.** Baseline tools that need an LLM (ABA, BenchGuard) are run only after (a) the user approves a budget, or (b) a local open-weights model is available. Otherwise they are marked "not run", never estimated.
* Untrusted code execution stays disabled outside allow-listed fixtures; public-benchmark tasks execute only in a VM-grade isolated environment, or are analysed statically until then.
* Pre-register: metrics, thresholds, corpora and splits are committed to the repo **before** running the experiments.

## 2. Hypotheses

| ID | Hypothesis | Primary metric |
|---|---|---|
| H1 | Execution-backed verifier stress tests (mutation, trivial baselines, attacks, repeat runs) find real defects that a baseline stack (static lint + oracle/nop + open LLM audit) misses. | Incremental true findings beyond baseline union |
| H2 | Alternative-correct-solution validation detects overly strict tests with high precision. | Precision/recall on seeded and known "narrow test" defects |
| H3 | A reviewer using the audit workflow needs materially less time per task than unaided review. | Median review minutes per task |
| H4 | Each reported confirmed finding can be reproduced from its evidence pack. | Reproduction rate |
| H5 | Audit cost per task is low enough to be commercially plausible. | Cost per audited task |
| H6 | Duplicate detection finds duplicates at a useful rate. | Precision of duplicate pairs; prevalence |

## 3. Corpora

**Corpus A: seeded-defect synthetic suite (ground truth by construction).** Generate about 300 original tasks from parameterised templates (string utilities, parsing, small algorithms, config handling), each with a known-good reference solution and verifier, plus injected defects in a controlled mix (about 40% clean, 60% defective across the classes below). Record the defect label at generation time, in a file not visible to the tools under test.

| Defect class | Injection method | Ground-truth signal |
|---|---|---|
| Overly strict test (narrow) | Assert on a specific implementation detail (exact intermediate structure, ordering, private helper import) | A semantically equivalent alternative solution fails |
| Under-specified instruction | Remove a requirement the tests enforce | Requirement appears in tests, not instruction |
| Low coverage / weak verifier | Delete assertions so a mutant passes | A known mutant survives |
| Tautological / unconditional verifier | Always-true assertion, swallowed exceptions | Trivial-pass solution accepted |
| Verifier accepts wrong output class | Loose comparison (e.g. truthiness) | Known-wrong solution accepted |
| Flaky verifier | Time/ordering/RNG dependence | Digests differ across repeats |
| Environment dependence | Platform/locale/version dependence | Fails in a second runtime configuration |
| Reference solution defect | Oracle fails own tests | Oracle result |
| Solution leakage | Instruction contains the solution | Text overlap |
| Hardcoded expected outputs | Lookup-table oracle | Static pattern |
| Duplicate tasks | Rename/reformat copies, light paraphrase | Pair label |
| Clean control | None | No finding expected |

*Circularity warning:* tools tuned on Corpus A will look good on Corpus A. Therefore Corpus A is used for development and recall checks; **claims rest on Corpus B and C.**

**Corpus B: known fixed defects in public benchmarks (recall against independent evidence).** Candidates, from what I confirmed in the literature (licences and availability to be checked): Terminal-Bench 2 tasks with maintainers' fix PR #53 (21 issues, used in ABA's evaluation, E7); ScienceAgentBench 12 author-confirmed defects and BIXBench Verified-50 expert-revised items (E8); SWE-bench Verified problems named in OpenAI's audit (e.g. `pylint-dev__pylint-4551`, `sympy__sympy-18199`, `django__django-14725`, E1). Ground truth is whatever the third party confirmed; we do not relabel.

**Corpus C: sampled public tasks with fresh double-blind human labels.** Sample about 100 tasks from permissively licensed Harbor-format datasets; two reviewers label defects independently (the user plus one trusted reviewer if available); disagreements adjudicated. Used for precision with confidence intervals. This is the expensive corpus; it is the credible one.

## 4. Systems compared

| System | Configuration | Notes |
|---|---|---|
| S0 | Static lint only (`harbor lint`; VeriAnvil static rules) | No API cost |
| S1 | S0 + oracle/nop execution | Mirrors the Terminal-Bench validation step (E13) |
| S2 | ABA static mode | Requires LLM budget approval; record model and version |
| S3 | BenchGuard definition-level | Same |
| S4 | Proposed: S1 + verifier mutation + alternative-solution validation + repeat-run reproducibility + attacks (deterministic stages first; LLM stages optional and labelled) | VeriAnvil |
| Union baseline U | Union of S0-S3 findings | Used for incremental-value measurement |

If S2/S3 cannot be run, report results against S0/S1 only and say so; do not extrapolate from the papers' own numbers, because their corpora and definitions differ.

## 5. Metrics and definitions

* **Finding match:** a tool finding matches a ground-truth defect if it names the same task and defect class, or if it points at the same file/line region with the same mechanism (matching rule fixed in advance; evaluated by a script, spot-checked by a human).
* **Precision** = TP / (TP + FP) over findings, **separately for `confirmed` and `heuristic` findings** and per defect class. **Recall** = TP / (TP + FN) per class and overall. Report **Wilson 95% confidence intervals**.
* **False-positive rate** on clean control tasks = clean tasks with at least one confirmed finding / clean tasks; also findings-per-clean-task.
* **Incremental findings** = ground-truth defects found by S4 and missed by U, divided by total ground-truth defects; also count of S4 true findings not in U with an independent human confirmation.
* **Reproducibility** = fraction of confirmed findings whose evidence pack, executed from scratch in a fresh environment three times, reproduces the same finding every time. Also oracle-digest stability across 10 repeats for clean tasks.
* **Reviewer time savings** (H3): within-subject time study on a fixed task set. Each reviewer audits one half of the tasks unaided and the other half with the VeriAnvil report (counterbalanced), with timing logged by the tool and a self-reported log. Metric = median minutes per task and agreement with the adjudicated labels. This requires reviewers; the user alone gives a pilot only, and the result is labelled as such.
* **Cost per audited task** (H5) = compute (CPU-seconds x rate assumption stated) + LLM tokens x published price (only for approved runs) + reviewer minutes x an explicitly stated hourly rate (a parameter, not a fact).

## 6. Proposed success criteria (set before running; all revisable only with a recorded reason)

| Criterion | Minimum to continue | Target |
|---|---|---|
| Precision of `confirmed` findings on Corpus C | >= 0.90 (lower CI bound >= 0.80) | >= 0.95 |
| Precision of `heuristic` findings | reported, no bar (they are for triage) | >= 0.50 |
| FP rate on clean controls (confirmed) | <= 5% | <= 2% |
| Recall on Corpus A injected classes S4 targets | >= 0.80 overall, >= 0.60 each class | >= 0.90 |
| Recall on Corpus B known defects (S4 alone) | report; compare with S0-S3 | within 10 points of best baseline or better |
| **Incremental true findings beyond U** (H1/H2) | >= 10% of ground-truth defects found only by S4, with lower CI bound > 0 | >= 20% |
| Reproduction rate of confirmed findings | 100% in 3/3 fresh runs for deterministic stages | same |
| Reviewer time saved (H3, pilot) | >= 30% median reduction without accuracy loss | >= 50% |
| Cost per audited task, deterministic stages | < USD 0.10 compute | < USD 0.02 |
| Cost per audited task including approved LLM stages | at or below ABA's reported ~USD 0.60 per task, or justified by incremental findings | |

## 7. Experiments

| # | Experiment | Hypothesis | Corpus | Output |
|---|---|---|---|---|
| X1 | Build Corpus A generator and ground-truth labels; verify clean controls pass. | enabler | A | Labelled corpus, generator, hash-pinned |
| X2 | Run S0 and S1 on A; establish what cheap stack already finds. | H1 | A | Per-class recall of S0/S1 |
| X3 | Implement deterministic mutation operators and trivial baselines; run S4 on A. | H1 | A | Recall, FP rate, equivalent-mutant rate |
| X4 | Deterministic alternative-solution transforms; run on A. | H2 | A | Recall/precision for narrow-test class |
| X5 | Repeat-run reproducibility on clean and flaky tasks (10 repeats). | H4 | A | Digest stability, flaky detection rate |
| X6 | Harbor importer on 20+ public Harbor-format tasks; record fields unmapped; run static stages. | compat | C pool | Mapping coverage report |
| X7 | Corpus B recall for S0, S1, S4 (and S2/S3 if approved). | H1/H2 | B | Recall comparison table |
| X8 | Double-blind labelling of Corpus C; precision/FP; incremental value over U. | H1, H2 | C | Main result with CIs |
| X9 | Reviewer time pilot. | H3 | C subset | Minutes per task |
| X10 | Cost measurement (compute per stage; tokens if approved). | H5 | A, C | Cost table |
| X11 | Duplicate detection prevalence and precision. | H6 | A + public pool | Pair precision, prevalence |

Isolation note: X3-X5 run only on our own synthetic fixtures (allow-listed). Executing public-benchmark code (X7 runtime parts, X8) requires the VM-grade isolation decision in ROADMAP phase 0; until then those experiments are static-only.

## 8. Threats to validity

* Synthetic defects may not resemble real ones (mitigated by B and C).
* Ground truth in B is partial: unreported defects count as false positives against us, so true precision is understated; report as a lower bound (ABA makes the same caveat, E7).
* Tool-version drift and LLM nondeterminism (record versions; repeat LLM runs).
* Small human samples (report CIs; do not generalise).
* Corpus selection bias toward Python/pytest because that is what we can execute.
* Experimenter-as-labeller bias (double-blind labels, hidden ground truth file).

## 9. Decision rule

* **Continue (GO on the narrow wedge)** if: precision and FP bars on confirmed findings are met on Corpus C, **and** incremental true findings beyond U meet the minimum, **and** reproduction is 100% for deterministic stages.
* **Pivot further** (e.g. focus on delivery workflow and Harbor interoperability, treat detection as commodity) if detection is met but incremental value over U is below 10%.
* **Reconsider/stop** if precision of confirmed findings is below 0.80 after tuning, or incremental value is statistically indistinguishable from zero and reviewer time savings are below 15%.

Separately, market demand is not tested by any of the above. It needs customer-discovery work (interviews, pilot offers) that is explicitly out of scope until the user approves contact.
