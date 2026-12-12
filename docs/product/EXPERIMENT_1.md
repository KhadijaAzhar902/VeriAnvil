# Experiment 1: does execution-backed verifier auditing add anything?

Run on 2026-12-12. Raw output: [experiments/diff1/results/](../../experiments/diff1/results/). Tool: [docs/AUDIT.md](../AUDIT.md).

## Short answer

On 21 synthetic Python tasks, yes: the prototype found 7 defective tasks that Harbor's lint, oracle and nop checks did
not flag, and Harbor flagged 2 that the prototype missed. This does **not** show the same on real benchmarks. The importer
could run **none** of the 89 Terminal-Bench 2 tasks.

## Setup

* **Corpus:** 21 original tasks in Harbor layout: 6 clean, 15 with one planted defect. Committed before the detector code.
* **Labels are provisional:** one author, no second reviewer. The same author wrote the corpus and the detector, so the
  planted defects and the detection methods are not independent. Treat the numbers as a check that the mechanisms work,
  not as accuracy on real data.
* **Baselines:** Harbor 0.28.0 `lint`, `run -a oracle`, `run -a nop` (real runs, one trial each). EvalForge's existing static
  rules, on the imported tasks.
* **Not run:** `harbor check`, BenchGuard and ABA all need a paid model. They may well find several of the defects below.
* **Host:** Windows 11, Docker VM with 8 CPUs and 7.7 GB, 4 jobs in parallel, no network in sandboxes, no paid API calls.

## Results against the pre-registered labels

Scored per (task, defect class); 15 labelled defects.

| System | TP | FP | Missed | Precision | Recall |
|---|---|---|---|---|---|
| Harbor lint | 1 | 0 | 14 | 1.00 | 0.07 |
| Harbor lint + oracle + nop | 3 | 2 | 12 | 0.60 | 0.20 |
| EvalForge existing static rules | 6 | 8 | 9 | 0.43 | 0.40 |
| Audit, confirmed findings | 9 | 1 | 6 | 0.90 | 0.60 |
| Audit, confirmed + heuristic | 10 | 1 | 5 | 0.91 | 0.67 |
| Audit without probe inputs, confirmed + heuristic | 10 | 3 | 5 | 0.77 | 0.67 |
| Harbor + audit confirmed | 11 | 2 | 4 | 0.85 | 0.73 |

**About the false positives.** `mean` was labelled "overly strict" only. Its reference solution also really fails: Python 3.12
sums floats with compensation and returns `0.19999999999999998`, not the value the test expects. Harbor's oracle and the
audit both caught this, so the "false positive" is a labelling mistake. Harbor's second one, `tags`, is the planted flaky
task failing on its single oracle run; the task is defective, the class is wrong. Adjudicated after the fact (provisional,
16 defects), audit confirmed findings are 10 TP, 0 FP; Harbor lint + oracle + nop is 4 TP, 1 FP.

**Clean tasks.** With probe inputs, none of the 6 clean tasks was flagged. Without them, 2 were (`chunk`, `max-run`): their
surviving mutants behave the same as the reference.

### Where they differ (confirmed findings)

| Only the audit | Only Harbor | Both | Neither |
|---|---|---|---|
| clamp, discount, leap-year, safe-divide, word-count (weak); caesar, parse-port (strict); tags (flaky, correctly classed) | optional-module (nop), unpinned-env (lint) | median | normalise-name (under-specified), top-scorer (strict), mean (strict), common-elements (strict, only as a heuristic) |

`tags` counts as audit-only because Harbor reported it as a failing oracle, not as flakiness.

The existing static rules are noisy on imported tasks: "Thin test suite" fires on most of them, and "Task has no rubric"
reports a *confirmed* medium finding on all 21, which would mark every Harbor import for review.

## Evidence, reproducibility and cost

* Three full runs gave the same 16 findings with identical variant IDs and result digests.
* All 14 findings that carry executable evidence reproduced from the saved report in new containers. The other 2 are static.
* Mutation: 207 mutants, 39 survived; 30 behaved differently on probes, 9 did not.
* Alternatives: 25 generated, 3 rejected, all 3 genuine.
* Audit: 433 sandbox jobs and about 1,290 container-seconds per run; **584 s, 617 s and 812 s** wall time for 21 tasks.
* Harbor: 197 s (oracle) and 184 s (nop) for the same tasks. The audit is about 1.5 to 2 times Harbor's combined time.
* One change was made after a first trial run: variant timeouts are capped relative to the oracle's runtime, because looping
  mutants were using the full 60 s. No tasks or labels changed.

## Real-world compatibility

Static import of [terminal-bench-2](https://github.com/harbor-framework/terminal-bench-2) at `2fd12b8` (Apache-2.0; nothing
executed): **0 of 89 tasks are auditable.** 87 have shell solutions that are not a single Python file write; 77 have tests
that use `/app` or `/tests` paths. Only 2 yielded a Python solution at all.

This is more than a missing feature. Most of those tasks ask an agent to change a system, so "mutate the Python solution"
does not apply to them.

## Does this support the pivot?

**Supports it**

* Running variants finds lenient and brittle verifiers that Harbor's deterministic checks passed.
* Every executable finding came with something a task author can re-run.
* It needed no model and no paid service.

**Challenges it**

* Nothing here is measured on real tasks, and the current approach cannot reach Terminal-Bench-style tasks at all.
* Precision depends on probe inputs that someone has to write. That is a cost to a customer.
* Under-specification, one of the defect classes that matters most, is not detected. `harbor check` targets it directly.
* LLM auditors, including BenchGuard with its optional execution mode, were not compared.

**Verdict:** the mechanism works on controlled data. The differentiation claim is still unproven. Do not make accuracy or
"better than" claims from this.

## Next milestone

**Experiment 2: find out whether this reaches real tasks, before building product around it.**

1. Survey permissively licensed public benchmarks for tasks with a Python solution and pytest-style checks, and count how many
   the importer can take. Stop and reconsider if there is no sizeable pool.
2. Add the `nop` check and support `/app` and `/tests` paths.
3. Run about 30 real tasks in isolation suitable for third-party code, with a second reviewer labelling if one is available.
4. Run one LLM auditor on the same tasks, if a budget or a capable local model is approved, to measure what execution adds.
