# Prioritised roadmap (proposal, nothing implemented)

Date: 2026-12-12. Companion to [PRODUCT_STRATEGY.md](PRODUCT_STRATEGY.md) and [VALIDATION_PLAN.md](VALIDATION_PLAN.md). Sizes are rough engineer-weeks for one developer and are my estimates, not measurements. Order is driven by (a) whether the item tests a hypothesis cheaply, (b) dependency on safe execution, (c) evidence of value.

## Update after the 3B probe run (2026-12-15): STOP (option D) on the standalone-product thesis, proposed, awaiting review

Evidence ([EXPERIMENT_3B.md](EXPERIMENT_3B.md)): 12 generic survivors, 0 real defects; 8 targeted probes, 8 of 8 reproduce documented 4.0 gaps, all already fixed in 4.1; **0 new findings** against a bar of five. The pre-agreed stop rule applies.

What this means for the plan:
- Stop building a dedicated Harbor-verifier audit product on the current evidence. Do not start the larger held-out study.
- Keep: the isolated execution method (sealed VM, probes), the eight-probe set, and the read-set, hard-coded-output and scan-scope probe families as internal tooling or as a module of a general harness.
- Optional, only if you choose to spend on it: one prospective test (probes generated without reading fix history, on tasks outside this sample, adjudicated by a second person). If it yields five confirmed new defects, reopen as GO.
- Still frozen: dashboards, hosted offering, new benchmark adapters. Outreach and interviews remain later.
- Terminology: the eight probe results are **known-defect reproductions** (fixes already shipped in 4.1), not new discoveries. New confirmed findings: 0. Closure and reopen conditions: [PROJECT_CLOSURE.md](PROJECT_CLOSURE.md). Accepted by you on 2026-12-15; milestone closed.
- Repo hygiene: the GitHub repo was found public on 2026-12-15 and was made private before the push; history was checked for credentials (none found; one synthetic AWS example key in a test fixture).

## Update after Experiment 2 (2026-12-12): proposed, awaiting review

See [EXPERIMENT_2.md](EXPERIMENT_2.md). Proposed focus: Harbor-format terminal tasks, audited by authors before
publishing. Estimates, not measurements.

| Order | Item | Weeks | Condition |
|---|---|---|---|
| G1 | Approve running Terminal-Bench tasks in a disposable isolated VM | - | your decision |
| G2 | Use each task's own image, verifiers offline, verdict read outside the container | 4-8 | G1 |
| G3 | Run on offline-capable TB 2.0 tasks, adjudicate, compare with the 2.1 repairs | 1-2 | G2 |
| Gate | At least 5 confirmed, adjudicated defects that oracle + nop misses; otherwise stop the pivot | - | G3 |
| Later | Format-aware damage; drop the newline check; per-language code mutation | 1-4 | gate passed |

Phase A and B below predate both experiments. Where they differ from this table, this table wins. Function-level format
adapters and further benchmark formats are on hold.

## Recommendation recap: PIVOT (narrow) to verifier-centric dataset auditing, gated by the experiments below

Continue only if the gate in VALIDATION_PLAN §9 is met.

## Phase 0: decisions and enablers (about 1-2 weeks, no features)

| Item | Why |
|---|---|
| Approve this strategy or redirect it | The user's review is the gate |
| **Execution isolation decision**: customer-hosted execution first; hosted execution of third-party code only with VM-grade isolation (gVisor/Kata/Firecracker) after a separate security design | Blocks all runtime work on public/customer tasks |
| Approve (or refuse) an LLM budget for baseline tools, or choose a local open-weights model | Needed for S2/S3 baselines |
| Check licences of candidate public corpora; check ABA/BenchGuard repo licences | Required before use |
| Naming decision timetable (no rename now) and trademark search by counsel | Collision found, MARKET_RESEARCH §6 |
| Re-verify unverified items: BenchProofer and the Amazon AutomationBench audit primary source | Avoid building on rumours |

## Phase A: measurement first (about 4-6 weeks)

Build only what is needed to run the validation experiments.

| Priority | Item | Effort | Depends on |
|---|---|---|---|
| A1 | Seeded-defect corpus generator and hidden ground truth (X1) | 1.5 | none |
| A2 | Harbor task importer (read-only), explicit "unmapped field" report (X6) | 1.5 | none |
| A3 | Verifier mutation engine: AST operators for Python solutions, trivial-solution baselines, equivalent-mutant filtering (X3) | 2 | existing runner, allow-listed fixtures only |
| A4 | Alternative-solution validation via deterministic transforms (X4) | 1.5 | A3 runner |
| A5 | Reproducibility evidence pack format (command, inputs, digests, expected/actual) and a `reproduce` command (X5) | 1 | existing digest code |
| A6 | Evaluation harness that scores any tool against ground truth: precision/recall/CIs/incremental value | 1 | A1 |
| A7 | Findings export: JSON + SARIF + GitHub-annotation output | 0.5 | none |

Exit criterion: X1-X5 and X7 (static parts) results written up honestly, including negative results.

## Phase B: only if Phase A gate passes (about 6-10 weeks)

| Priority | Item | Effort | Notes |
|---|---|---|---|
| B1 | Batch audit: manifest of many task directories, per-task isolation, resumable, cost caps | 2 | Reuse queue/governor |
| B2 | Shell/`test.sh` and reward-file verifier runner; shell solutions | 2 | Needed for Harbor runtime auditing; requires isolation decision |
| B3 | Customer-hosted runner: CLI/GitHub Action that executes stages in the customer's CI and uploads only findings (optional) | 2 | Addresses confidentiality barrier |
| B4 | Pre-delivery audit report: package hash, tool/ruleset versions, methodology and limitations, findings with evidence, reproducibility results, coverage of what was and was not analysed | 1.5 | Reuse report generator |
| B5 | Duplicate-task detection (normalised text/AST similarity; optional embeddings) | 1 | X11 informs priority |
| B6 | Requirement-to-test traceability: keep annotation-based; add **heuristic** LLM-assisted requirement extraction only if approved | 1-2 | Labelled heuristic |
| B7 | Finding review workflow: states (open, accepted, waived, fixed), owner, comments, waiver reason, re-audit linking via fingerprints; GitHub issue export | 2-3 | Needs Phase 6 auth for multi-user |
| B8 | QC time/cost analytics from measured stage times plus reviewer time logs | 1 | After X9 |

## Phase C: hosted offering (only after demand evidence)

Phase 6 (auth, RBAC, tenancy, audit log) as already planned; VM-grade isolation for hosted execution; data retention and deletion policy; rename/rebrand; pricing experiments. Do not start without at least one real design partner.

## Deprioritise / freeze

* Model-comparison analytics, trend charts, cost-by-model dashboards, regression heatmaps (commodity; keep as-is, no new work).
* Real LLM-provider adapters, billable paths (not needed for auditing).
* Expanding the model-eval UI.
* Enterprise features before a design partner.
* Other benchmark formats beyond Harbor (investigate after X6).

## Key risks to schedule

| Risk | Checkpoint |
|---|---|
| Incremental value small | End of Phase A: stop/pivot per VALIDATION_PLAN §9 |
| Execution isolation too expensive | Phase 0 decision; fall back to customer-hosted only |
| ABA/BenchGuard add execution-based checks meanwhile | Re-scan the literature at the start of each phase |
| Name conflict | Decide before any public repo, package or domain is created |

## What I need from the user (decisions, not questions to block this review)

1. Accept, modify or reject the PIVOT recommendation.
2. Whether to approve an LLM budget or local model for baseline comparison.
3. Whether any reviewer besides you can be available for the labelling and time studies.
