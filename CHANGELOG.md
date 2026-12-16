# Changelog

## Public release (2026-12-16)
- Apache-2.0 licence and NOTICE; contributing and security policies; rewritten architecture document.
- Static, read-only public demo with a landing page and a research page; search and filters on benchmark and findings lists.
- Research closed: known verifier fixes reproduced, no new defects found (docs/product/PROJECT_CLOSURE.md).

All notable changes. Versions follow the phase that introduced them; the running version is reported by `GET /health/ready`.

## Unreleased - verifier audit prototype
- Renamed EvalForge to VeriAnvil. Legacy identifiers are listed in docs/LEGACY_NAMES.md.
- New design system with light, dark and system themes, a collapsible sidebar and a new logo.
- The Compose project name is pinned so existing volumes survive a directory rename.
- `python -m app.audit.state`: experimental audit for shell tasks that judges a verifier by the file states it accepts. Synthetic fixtures only; see docs/product/EXPERIMENT_2.md.
- Static survey of public benchmarks (experiments/diff2/survey.py) and a correction to one Experiment 1 label.
- The sandbox accepts extra tmpfs mounts from a fixed list.
- `python -m app.audit`: audits Harbor-layout Python tasks for lenient, strict, flaky or broken verifiers, with re-runnable evidence. See docs/AUDIT.md.
- Synthetic corpus, provisional labels and a comparison with Harbor's lint, oracle and nop checks under experiments/diff1.
- Sandbox payload packing is now a shared helper (`pack_payload`).
- Hostile sample archives are generated on demand instead of being committed.

## 0.5.0 - Phase 5: regression intelligence, analytics, quality gates
- Version intelligence: `GET /api/v1/versions/compare` diffs two versions of a benchmark by stable finding fingerprint (new / resolved / unchanged / severity-changed) and compares manifests, tasks, rubrics, static verdicts and runtime results, with plain-language impact notes.
- Evaluation regression engine: immutable baseline snapshots, baseline-vs-candidate comparison with configurable thresholds, task-level regression detection, trial-consistency analysis, and explicit handling of incomparable runs, missing data and insufficient samples (never zero, never a pass).
- Quality gates: versioned policies, PASS / FAIL / INCONCLUSIVE decisions with evidence, recorded history.
- `evalforge check` CLI (stdlib only) with documented exit codes and JSON output; GitHub Actions example in `docs/examples/`.
- Analytics API and JSON / CSV / HTML reports; Regression, Gates and Analytics UI; evaluation summaries on Overview and System.
- Migration `0005` (additive): `eval_baselines`, `quality_policies`, `quality_checks`, `regression_reports`.
- CORS origins are explicit and configurable (`CORS_ORIGINS`, default `http://localhost:3000,http://127.0.0.1:3000`); the wildcard is never used.
- **Security tightening:** model-generated code is only executed for predefined mock outputs. `MODEL_CODE_EXEC_PROVIDERS` (default `mock`) controls which providers' code may enter the sandbox; the API refuses other providers and the exec worker re-checks per job. An allow-listed benchmark does not make generated code trusted.

## 0.4.0 - Phase 4: LLM evaluation and failure analysis
Provider abstraction (mock, Ollama, OpenAI-compatible, OpenAI, Anthropic, Gemini) with a billable-call gate, evaluation engine, evidence-based failure classification, trace explorer and evaluation UI. Migration `0004`.

## 0.3.0 - Phase 3: sandboxed execution
Docker-sandboxed oracle and negative-control validation for allow-listed synthetic fixtures; operator-token control; resource governor. Migration `0003`.

## 0.2.0 - Phase 2: ingestion and static QC
Secure ZIP ingestion, 53-rule static QC engine, GO / REVIEW / NO-GO verdicts, findings UI.

## 0.1.0 - Phase 1: foundation
API, worker, database, frontend shell.
