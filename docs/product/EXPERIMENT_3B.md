# Experiment 3B: adjudication of the 12 survivors and why the documented fixes were missed

Date: 2026-12-15. Evidence: `experiments/diff3/results/` (`survivors.json`, `adjudication.json`, `probe-text.json`). One reviewer (the tool author with an AI assistant), so none of this is independently confirmed. Scope was kept narrow: no new large run, no VM rebuild.

## Recommendation: PIVOT (narrowest form), with a hard STOP trigger. GO is not supported.

Original criterion, unchanged: at least five independently confirmed defects that the Harbor baseline misses.
Measured: **0 additional defects** and **1 known defect reproduced** (one distinct defect, one reproduction). That is 1 of 5, and the one came from a probe I designed after reading the change log, so it is not a discovery.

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

## 4. Targeted regression probes (designed; only P-S3 has been run)

| Id | Task, change | Candidate | Expected 4.0 / 4.1 |
|---|---|---|---|
| P-C1 | cargo 2.2.0 | planner that copies a precomputed plan and ignores inputs | accept / reject |
| P-C2 | cargo 2.3.0 | plan with a placeholder date or wrong aircraft type | accept / reject |
| P-C3 | cargo 2.3.0 | summary total distance that omits the return leg | accept / reject |
| P-C4 | cargo 2.4.0 | magnetic heading equal to the true heading (declination ignored) | accept / reject |
| P-S1 | session 2.2.0 | gc reclaims fired sessions at once | accept / reject |
| P-S2 | session 2.2.0 | watermark uses the maximum, not the minimum, across active sources | accept / reject |
| P-S3 | session 2.3.0 | valid source mentioning a flagged word in a comment | reject / accept (**run: confirmed**) |
| P-W1 | wal 2.4.0 | swallow exceptions outside the logging module | accept / reject |

Each is a deliberate edit to the oracle output, judged by both verifiers with the existing harness. Cost estimate: about one day including fixing the CPU and dependency blockers for the paused tasks. They are regression tests derived from known changes, so a pass shows the method reproduces fixes, not that it finds unknown ones.

## 5. Recommendation

- **GO: not supported.** 0 additional defects, 1 reproduction, against a bar of 5.
- **STOP: not yet forced.** The probe route works when pointed at a documented change, and 3 of the 8 probes exercise untested verifier paths.
- **PIVOT (narrow):** run the eight probes once on the usable tasks. **Hard stop:** if the probes plus adjudication do not reach five independently confirmed, baseline-missed defects, or if the only confirmed defects are reproductions of fixes the maintainers already shipped, take option D and stop.
- A product that only reproduces already-fixed defects has little to sell. The open question is whether the same probe style finds defects the maintainers have not fixed yet, and nothing here shows it does.
