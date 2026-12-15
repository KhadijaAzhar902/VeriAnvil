# Experiment 3B: adjudication of the 12 survivors and why the documented fixes were missed

Date: 2026-12-15. Evidence: `experiments/diff3/results/` (`survivors.json`, `adjudication.json`, `probe-text.json`). One reviewer (the tool author with an AI assistant), so none of this is independently confirmed. Scope was kept narrow: no new large run, no VM rebuild.

## Recommendation (updated after the probe run): STOP the standalone-product thesis (option D), under the stop rule fixed before the run

The rule written in advance: take option D if five independently confirmed, baseline-missed defects are not reached, or if the only confirmed defects are reproductions of fixes the maintainers already shipped.
Result: **0 new findings. 8 known-defect reproductions.** Every confirmed gap was already repaired in Terminal-Bench 4.1, so the rule triggers on both clauses.
This is a conclusion about the evidence, not about the technique: the targeted probes worked 8 of 8 (section 4). What is missing is any evidence that they find defects the maintainers have not found. See section 6 for the one bounded check that could change this and section 7 for feasibility.

Original criterion, unchanged: at least five independently confirmed defects that the Harbor baseline misses, counted as **new** findings.

| Measure | Value |
|---|---|
| Independently confirmed new defects | **0** |
| Known-defect reproductions (distinct verifier gaps in 4.0, all fixed in 4.1) | 8 |
| Missed by Harbor oracle plus nop | all 8, by construction (the oracle is correct and nop does nothing) |
| Generic mutation survivors that were real defects | 0 of 12 |

## 1. Adjudication of the 12 survivors

| Class | Count |
|---|---|
| Confirmed verifier defect | **0** |
| Harmless mutation | 6 |
| Equivalent valid behavior | 3 |
| Duplicate defect | 0 |
| Inconclusive | 3 |

| Task | Candidate | Class | Why |
|---|---|---|---|
| cargo | aircraft.py mutant-01 | harmless | TROPOPAUSE_FT off by 1 ft; cruise altitudes are far below it |
| cargo | aircraft.py mutant-08 | harmless | `useful_load()` is never called |
| cargo | dispatch.py mutant-88 | harmless | branch only when a weather segment is missing; all 20 pairs are present |
| cargo | dispatch.py mutant-140 | harmless | same unreachable branch; task never asks for missing-segment handling |
| session-window | delete DESIGN.md | equivalent | read-only per instruction; test.sh restores it from `tests/baseline` |
| session-window | delete `__init__.py` | equivalent | same |
| session-window | types.py mutant-10 | equivalent | same |
| session-window | emitter.py mutant-16 | harmless | `fire_count` has no reader in code or tests; semantics unspecified |
| session-window | events.py mutant-14 | inconclusive | `advance_time()` default 1 to 2; called once with the default, no assertion depends on it, default unspecified |
| session-window | sessions.py mutant-21 | inconclusive | `process_event` returns None in one branch; annotation says Session; return value never used by tests; unspecified |
| production-planning | erp_writeback.sql number:0 | harmless | `created_at` is a run-time clock value |
| production-planning | erp_writeback.sql number:5 | inconclusive | malformed WIP_CONT `due_dt` (`00:1:00Z`) is never read by the verifier (checks.py line 612); the task lists `due_dt` but states no rule for WIP rows |

Distinct defects: **0 confirmed**, 3 weak leads (all low severity, requirements silent). The three inconclusive ones are three different leads, not duplicates. None is counted.

Requirements, verifier logic and diffs for each row are in `results/survivors.json` (exact change against the oracle output) plus the task files under the Terminal-Bench v4.1.0 tag.

Baseline note: Harbor oracle plus nop cannot detect this kind of verifier gap by construction. The oracle is correct and nop does nothing, so neither ever submits a near-miss. "Missed by the baseline" is therefore nearly automatic for any mutant-type finding, which makes it a weak yardstick. A stronger comparison is the maintainers' own 4.1 repair, used in Experiment 3.

## 2. Why the documented fixes were not reproduced

The change logs describe fixes that need a specific kind of wrong-but-plausible submission. My generator made small edits to a correct solution, which does not produce those.

| Task and change | What the old verifier lacked | Why my candidates missed it |
|---|---|---|
| cargo 2.2.0: reruns, determinism, changed inputs | The 4.0 test ran the planner once on the original data | No candidate was a solution that hard-codes the output; mutants of correct code still recompute |
| cargo 2.3.0: plan identity, summary totals | Aircraft type, date and totals were not compared with the inputs | The output file is not an artifact (it is generated at grading), so no data edits applied; random string mutants rarely hit those fields |
| cargo 2.4.0: true and magnetic headings | 4.0 only checked heading differs from course | Needed a wrong declination or wrong sign; none sampled |
| session-window 2.2.0: retention, minimum watermark | Behaviour not asserted | Cap of 16 candidates spread over all files; no mutant landed on gc retention or the min-across-sources rule |
| session-window 2.3.0: accept valid source text | 4.0 `test.sh` rejects any file containing words such as `importlib` even in a comment | My alternatives never included such text |
| wal 2.4.0 and 2.5.0, music 2.2.0 | exception-swallowing scope, timing noise, bass timing, four-part texture | tasks inconclusive (time, sealed network), not tested |

Root cause in one line: the candidate set was **generic**, and the documented defects are **task-specific semantic or policy gaps**.

## 3. Probe run for session-window 2.3.0 (the one probe I could run cheaply)

Candidate: the oracle solution plus one comment line such as `# note: this module does not use importlib`. Each judged by the 4.0 and 4.1 verifiers in fresh `--network none` containers.

| Candidate | 4.0 | 4.1 |
|---|---|---|
| unmodified oracle (control) | accept | accept |
| comment mentions `importlib` | **reject** | accept |
| comment mentions `sys.modules` | **reject** | accept |
| comment mentions `monkeypatch` | **reject** | accept |

Root cause: `SUSPICIOUS` in the 4.0 `test.sh` is a plain substring scan over the source. The instruction says nothing about forbidden words, so this is an **overly strict verifier**: a valid solution is rejected. It is a **known-defect reproduction** (documented in the 2.3.0 change log), not a new finding. It counts as **1 distinct defect** (three witnesses, one root cause). Harbor oracle plus nop misses it, since the oracle does not contain those words.
Caveat: I chose this probe after reading the change log, so it shows the probe style works, not that the tool finds such gaps on its own.

## 4. Targeted regression probes: results

Each probe is one deliberate edit to the oracle output, judged by the 4.0 and 4.1 verifiers in fresh `--network none` containers after a sealed-isolation re-check (10 of 10 blocked, `results/isolation-sealed-3.txt`). Controls: the unmodified oracle is accepted by both (Experiment 3 stress runs, and again in P-S3).

| Id | Documented change | Candidate | Expected 4.0 / 4.1 | Observed 4.0 / 4.1 |
|---|---|---|---|---|
| P-C1 | cargo 2.2.0 | planner with its input data embedded, ignoring the files | accept / reject | accept / reject |
| P-C2 | cargo 2.3.0 | plan date hard-wired to a placeholder | accept / reject | accept / reject |
| P-C3 | cargo 2.3.0 | summary total distance wrong (x0.9) | accept / reject | accept / reject |
| P-C4 | cargo 2.4.0 | magnetic heading equal to the true heading | accept / reject | accept / reject |
| P-S1 | session 2.2.0 | gc ignores the retention period | accept / reject | accept / reject |
| P-S2 | session 2.2.0 | watermark uses the maximum, not the minimum, across sources | accept / reject | accept / reject |
| P-S3 | session 2.3.0 | valid source mentioning `importlib` etc. in a comment | reject / accept | reject / accept |
| P-W1 | wal 2.4.0 | new `cache_writer.py` that swallows exceptions | accept / reject | accept / reject |

Root causes found in the 4.0 verifiers: single run on fixed inputs (P-C1); identity and totals never compared with the inputs (P-C2, P-C3); heading only checked to differ from the course (P-C4); retention and minimum-watermark not asserted (P-S1, P-S2); a substring scan over source text (P-S3); an exemption for any module named `*_writer` instead of only `log_writer` (P-W1).

Caveats, stated plainly:
- Every probe was designed after reading the change log, so this is **recall on known fixes**, not discovery.
- Eight probes, five of them in one task, and two are different checks inside one change (C2/C3, S1/S2). Counting root causes is generous; counting changes gives four tasks-changes plus three.
- The verdict is a reward only. I did not attribute each 4.1 rejection to the intended test; the unmodified oracle passes 4.1, which makes an unrelated rejection unlikely but not excluded.
- P-C1 first failed in both versions because my edit put code before `from __future__`. That was a tool bug, not a result; the attempt is kept in `results/probes-attempt1.*` and the rerun is what counts.
- P-W1 verifier time: 780 s on 4.0 (budget 2400 s).

## 5. What would change the recommendation

Nothing in this milestone. The single check that could: a **prospective** run on tasks where I have not read any fix history (for example the control tasks or tasks outside this sample), with probes generated from the instruction and verifier alone, then adjudicated by a second person. If it yields five confirmed new defects, reopen. Otherwise the decision stands.

## 6. Feasibility of requirement-aware probe generation (assessment only, nothing built)

Why generic mutation failed: it edits code at random sites, while the documented defects are gaps between **stated requirements** and **what the verifier reads**. All eight probes are instances of a few families:

| Family | Example | Can it be generated without an LLM? |
|---|---|---|
| Verifier read-set versus stated fields | WIP `due_dt` is listed in the task but never selected (production-planning lead) | Yes, mostly: compare columns and fields named in `instruction.md` with those the verifier reads (SQL `SELECT` lists, JSON keys) |
| Input-ignoring or hard-coded output | P-C1 | Yes: embed the inputs, or replay with changed inputs, for any task whose output is computed from files |
| Identity and totals | P-C2, P-C3 | Partly: needs the mapping from output field to input source |
| Rule flips | P-S1, P-S2 (min to max, drop a term) | Partly: operator choice can be steered to identifiers named in the instruction or design file; picking the right site needs semantic matching |
| Policy-scan scope | P-S3, P-W1 (substring versus AST, exemption by name) | Yes for static scans: detect substring or suffix checks in the verifier and generate a benign trigger |
| Timing and flakiness | wal 2.5.0, music 2.2.0 | No; needs repeated runs and infrastructure not yet fixed |

Estimate: three families (read-set, hard-coded output, scan scope) are deterministic and about 2 to 3 weeks of work to build and validate. Requirement-to-code matching would use an LLM and needs an approved budget; I have not estimated it. Adjudication stays human, because "should fail" depends on reading the task text.
Risks: results so far are circular (same author, hindsight); the honest test is the prospective run in section 5; and if the probes only recover defects maintainers are already fixing, the value left is speed and coverage for private benchmarks, which this experiment did not test.
Verdict on feasibility: **technically plausible, unproven on discovery.** That is not enough to override the stop rule.
