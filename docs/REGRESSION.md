# Phase 5: regression intelligence, quality gates and analytics

All endpoints are under `/api/v1`. Reads are open (local-only deployment, no auth system until Phase 6); every write needs the operator token (`Authorization: Bearer <OPERATOR_TOKEN>`).

## Version intelligence
`GET /versions/compare?base=<version_id>&candidate=<version_id>`

Findings are matched by their **fingerprint** (`sha256(rule | task | file | key evidence)`), which excludes the version label, message prose and severity. A finding is therefore *new* (candidate only), *resolved* (base only), *unchanged*, or *severity_changed* (same fingerprint, different severity; direction `escalated`/`reduced`). The response also contains manifest field changes, added/removed/changed tasks (instructions, specification, environment, rubric criteria), static and runtime verdict changes, a list of `missing` data (e.g. no runtime validation for a version) and `impact` notes, each with its evidence. Missing QC data is reported, never presented as "no findings".

## Evaluation regression
Baselines (`POST /regression/baselines {run_id, name, note, make_default}`) are **immutable snapshots** of the reduced trial data of a completed run, so a baseline stays valid if its source run changes. Only the `is_default` pointer is mutable (`POST /regression/baselines/{id}/default`). Names are unique per benchmark.

`POST /regression/compare {candidate_run_id, baseline_id | base_run_id, thresholds?, pairs?}` stores and returns a report. Rules:

* **Scored trials only.** `provider_error`, `infrastructure_error`, `inconclusive` and `benchmark_defect` trials are *excluded* (counted and shown per category); trials that did not complete are *missing*. Neither is a zero, neither is a success.
* **Compatibility.** Different benchmarks, different scoring assertions, or non-completed runs => verdict `incomparable`, no scores compared. Prompt / benchmark-version / trial-count differences are reported (`compatibility.differs`). A task is compared only if its definition hash (instructions, rubric, reference) is identical on both sides. Mock results are never paired with real ones.
* **Model matching.** Automatic: identical provider+model+parameters, then the same model with different parameters (if unambiguous). Explicit `pairs` allow model-vs-model comparisons. Unmatched configurations are listed.
* **Task status:** `regression` (mean score dropped by >= `score_drop`, inclusive), `improvement`, `stable`, `insufficient_samples` (fewer than `min_samples` scored trials on a side), `incomparable`, `missing_in_base`, `missing_in_candidate`. Each row carries `confidence` (`low` if trials disagree or fewer than 3 samples) and `within_noise`.
* **Metrics:** mean score, pass rate, latency p50/p95, tokens per trial, cost per trial — `unavailable` with a reason when data is missing (cost is never reported for mock results).
* **Verdict:** `regression` (any task regression or metric breach), `no_regression`, `inconclusive` (nothing comparable), `incomparable`.

Default thresholds: `score_drop 0.10`, `pass_rate_drop 0.10`, `latency_increase_pct 50`, `token_increase_pct 50`, `cost_increase_pct 50`, `min_samples 2`, `consistency_range 0.30`.

Reports: `GET /regression/reports`, `/regression/reports/{id}`, `/regression/reports/{id}/report?format=json|html|csv`.

## Quality gates
A policy is an immutable, versioned object (identical content re-uses the version):

```json
{
  "static":     {"max_critical_findings": 0, "max_high_findings": 2, "allowed_verdicts": ["GO", "REVIEW"]},
  "runtime":    {"required": true, "allowed_verdicts": ["PASS"]},
  "evaluation": {"min_mean_score": 0.7, "min_pass_rate": 0.5, "max_failure_rate": 0.5, "max_provider_error_rate": 0.2,
                 "min_scored_trials": 4, "max_latency_p95_ms": 30000, "max_cost_per_trial_usd": 0.05, "models": ["gpt-x"]},
  "regression": {"max_score_degradation": 0.05, "max_regressed_tasks": 0, "require_baseline": true, "thresholds": {"min_samples": 3}}
}
```

`POST /quality/policies {name, config}`, `GET /quality/policies`, `POST /quality/check`, `GET /quality/checks[/id[/report]]`.

`POST /quality/check` takes `version_id` (or `benchmark` slug + `version` label), optional `eval_run_id` (default: latest completed evaluation of the version) and `baseline_id` (default: the benchmark's default baseline), and `policy_id` | `policy_name`[+`policy_version`] | inline `policy`. Each check is `PASS`, `FAIL` or `INCONCLUSIVE`; **missing or insufficient evidence is INCONCLUSIVE, never PASS** (no QC run, no runtime validation, too few scored trials, no baseline, incomparable runs, cost for mock data). Decision precedence: any FAIL => FAIL, else any INCONCLUSIVE => INCONCLUSIVE, else PASS. Thresholds are inclusive limits (a value equal to the limit passes).

## CLI
`cli/evalforge_cli.py` (standard library only; wrappers `cli/evalforge`, `cli/evalforge.cmd`):

```
export EVALFORGE_API=http://127.0.0.1:8000 EVALFORGE_TOKEN=...   # token = server OPERATOR_TOKEN
python cli/evalforge_cli.py check --benchmark synthetic-eval-suite --version 1.0.0 --policy standard [--run-id ID] [--baseline-id ID]
python cli/evalforge_cli.py check --version-id ID --policy-file policy.json --json --output result.json
```

| exit | meaning |
|---|---|
| 0 | PASS |
| 1 | FAIL (or INCONCLUSIVE with `--strict`) |
| 2 | INCONCLUSIVE: evidence missing/insufficient, nothing failed |
| 3 | usage / configuration error (bad args, unknown benchmark/version/policy, invalid policy file) |
| 4 | API unreachable or server error |
| 5 | authorization: token missing/wrong, or `OPERATOR_TOKEN` not configured on the server |

`--github` emits `::error`/`::warning` annotations and appends a table to `$GITHUB_STEP_SUMMARY`. `--no-record` skips storing the decision. A GitHub Actions example is in `docs/examples/evalforge-quality-gate.yml` (an example only; nothing is installed under `.github/workflows`).

## Analytics
`GET /analytics/summary` and `/analytics/{quality|models|failures|regressions|findings|resources|configs}` with filters `benchmark_id`, `version_id`, `provider`, `model`, `date_from`, `date_to` (ISO-8601, applied to run/version creation time). `GET /analytics/report?format=json|html` (whole summary) or `format=csv&section=<name>`. CSV cells that start with `=`, `+`, `-` or `@` are prefixed with `'` to neutralise spreadsheet formula injection; the HTML report escapes all values and embeds no script.

Mock-provider data is flagged everywhere (`is_mock`, `contains_mock`, banners in the UI and reports).

## Security notes
* Generated code executes only for predefined mock outputs (`MODEL_CODE_EXEC_PROVIDERS=mock`). Run creation for other providers is refused (403 `EXECUTION_NOT_PERMITTED`) and the exec worker re-checks each job. Allow-listing a benchmark does not make model-generated code trusted.
* Untrusted (uploaded) code execution remains disabled. Authentication and RBAC are out of scope until Phase 6.

## Limitations
* Statistics are descriptive (means, ranges, thresholds); no significance testing. `within_noise` / `confidence` are heuristics.
* Analytics are computed on demand over the local database; very large histories would need pre-aggregation.
* Baselines snapshot reduced trial data (scores, categories, latency, tokens, cost), not responses.
