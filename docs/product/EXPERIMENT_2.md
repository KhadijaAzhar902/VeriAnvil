# Experiment 2: real-world compatibility and shell-task feasibility

Date: 2026-12-12. Companion documents: [BENCHMARK_COMPATIBILITY.md](BENCHMARK_COMPATIBILITY.md),
[ADAPTER_ARCHITECTURE.md](ADAPTER_ARCHITECTURE.md), and the
[Experiment 1 adjudication](../../experiments/diff1/ADJUDICATION.md).

## Short answer

* **Real benchmarks: VeriAnvil can audit none of the surveyed agent benchmarks today.**
* **Method: judging verifiers by the file states they accept works on small synthetic shell tasks,** without parsing the
  solution's language. It is not a new idea (see below).
* **Recommendation: C**, narrow to Harbor-format terminal tasks before publication, behind a gate with a stop condition.
  If the gate fails, take D.

## Method

Order, visible in Git history: survey, then held-out fixtures and labels (`9433bf3`), then the checker developed against
eight separate practice tasks (`eee4b10`), then one allow-list fix, then one scored run on the held-out set
(`450822b`). The checker was not changed after that run.

15 held-out tasks: 4 clean, 11 with 12 labelled defects. "Oracle + nop" means "the reference passes five times and doing
nothing fails", computed from the same runs. It stands in for the simplest automated check. **Harbor and the research
auditors were not run on these tasks.**

## Results (held-out, provisional labels)

| Check | TP | FP | Missed | Precision | Recall |
|---|---|---|---|---|---|
| Oracle + nop | 2 | 0 | 10 | 1.00 | 0.17 |
| State audit, confirmed only | 11 | 0 | 1 | 1.00 | 0.92 |
| State audit, confirmed + heuristic | 11 | 3 | 1 | 0.79 | 0.92 |

185 sandbox jobs, 299 s wall time, 4 in parallel, no paid API. Report and scores:
[`experiments/diff2/results/`](../../experiments/diff2/results/).

* **Missed:** `merge-configs`. The verifier only checks that the output is valid JSON. Every damage operation also broke
  the JSON, so the verifier rejected it for the wrong reason. It needs format-aware damage (change a value).
* **False positives (all heuristic):** `rotate-log`, `sorted-words` and `user-report`, each flagged `overly_strict` for
  rejecting a toggled final newline. On this set that operation found nothing that another check had not, so it should be
  dropped or made informational.
* **Inconclusive:** `build-stamp` and `file-manifest` got no mutation analysis, because the reference does not pass
  consistently. Their flaky and broken-reference findings stand.
* **Flaky detection is probabilistic.** With a 50/50 verdict and five repeats it is missed about 6% of the time.
* **Repeat run:** a second held-out run with unchanged code gave the same 25 findings (task, defect, confidence, message).

### Why 11 of 12 overstates it

One author wrote the tasks, the labels and the checker, and the damage operations were already designed when the
held-out tasks were written. Committing them first stops later tuning, not that bias. The tasks are tiny, their
instructions name every file (which "confirmed" relies on), and everything they require is visible in files.

## What changed in the code

`app/audit/state/` (new), an allow-listed set of extra `tmpfs` mounts in the sandbox, and unit tests. The Experiment 1
auditor, corpus and results are unchanged, apart from a new optional argument on its trust check. This is **not** general
shell support: see the limits in the architecture document.

## Competitive evidence

Read from the abstract or article pages; no code from these was run or compared.

| Work | What it reports | What it means for us |
|---|---|---|
| [Side-effect loopholes, Oct 2026](https://arxiv.org/abs/2610.09142) | Mutates correct end states to find AppWorld and WorkArena verifiers that accept unrequested changes | Our core method is already published. No novelty claim |
| [Benchmarks as Software, Nov 2026](https://arxiv.org/abs/2611.08417) | Audit of Terminal-Bench 2.0 found issues in 28 of 89 tasks (57% of them instruction-verifier mismatch) using LLM auditors, oracle checks, community reports and human review | Real defects are common. The largest class needs reading comprehension, which our checker lacks |
| Same paper | 57.1% precision, 71.4% recall against the final repairs (retrospective, by their account) | A published bar to compare against, not one we have met |
| [VerifierBench, Oct 2026](https://arxiv.org/abs/2610.28679) | Six-check audit of verifiers, including mutation testing as summarised in search results | Verifier auditing is active research |
| [Terminal-Bench 4.1 notes](https://snorkel.ai/blog/terminal-bench-4-1-hardens-the-verifiers-behind-the-scores/) (vendor) | Maintainers hardened verifiers and isolation themselves | Leading benchmark teams do this work in-house |

Earlier findings on BenchGuard, the ABA auditor and Harbor's own checks are in
[COMPETITIVE_ANALYSIS.md](COMPETITIVE_ANALYSIS.md).

## Decision

| Option | For | Against |
|---|---|---|
| A. Stay Python-focused | Works today; up to 964 function tasks could be adapted (estimate) | Old, public, output-scored datasets; no evidence anyone would pay to audit them. 0 of 89 TB2 tasks run |
| B. Go language-independent | State checks worked on synthetic tasks; TB2 deliverables span at least 7 languages | Files are only part of the state; code deliverables still need per-language mutation; SWE, OSWorld and tau-bench each need their own environment |
| **C. Narrow: Harbor-format terminal tasks, for authors before publishing** | One format covers TB2 and the Harbor registry; authors already have images and CI; runs on their machines, so no hosted execution of strangers' code | Free checks from Harbor and Terminal-Bench maintainers; unvalidated demand |
| D. Drop the commercial pivot | Published work covers the method; no customer evidence | Gives up before testing on a single real task |

**Recommendation: C, conditionally.** It is the only option with a cheap, decisive next test against outside ground
truth. It is not a finding that a market exists.

### Gate (proposed, needs your approval)

1. Allow running Apache-2.0 Terminal-Bench tasks inside a disposable, isolated virtual machine. Today's rules forbid it.
2. Run the state checks on the offline-capable Terminal-Bench 2.0 tasks (estimate: at most 53), using each task's image.
3. Check first that the revision surveyed (`2fd12b8`) really is 2.0; the survey did not establish it.
4. Adjudicate every confirmed finding, and compare with the Terminal-Bench 2.1 repairs, which we did not write.

**Continue** only if at least 5 confirmed findings hold up *and* oracle + nop misses them. **Otherwise take D** and keep
VeriAnvil as an open portfolio or internal tool. The threshold is a judgement, set before seeing any real result.

**Estimated effort:** 5-8 engineer-weeks (VM isolation and task images 3-5, offline verifier dependencies 1-2, running
and adjudicating 1-2). These are estimates.

### Not proposed

No customer outreach, no hosted execution, no SWE-bench environments, no desktop or database benchmarks, no claim of
being better than any other tool.
