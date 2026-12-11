# Phase 4: LLM evaluation and failure analysis

## Providers
| id | billable | notes |
|---|---|---|
| `mock` | no | deterministic simulator, always available, results flagged `is_mock` / `contains_mock_results` |
| `ollama` | no | needs `OLLAMA_BASE_URL` |
| `openai_compatible` | no if the host is local | `OPENAI_COMPAT_BASE_URL`, optional key |
| `openai`, `anthropic`, `gemini` | **yes** | key required |

**Billable gate** (403 `PROVIDER_NOT_PERMITTED` otherwise): `LLM_BILLABLE_ENABLED=true` AND key configured AND the run created with `approve_billable=true`. No billable call was made during development.
Credentials are `SecretStr` settings, sent in headers only, and masked by `app/llm/redact.py` in errors, stored responses, API output and reports. `/providers` returns only `configured` booleans.
Calls have timeouts and bounded retries (`Retry-After` is honoured, capped by `LLM_MAX_RETRY_WAIT_S`); permanent errors (auth, bad request) are not retried. Concurrency per provider is limited through Redis (`LLM_MAX_CONCURRENT_PER_PROVIDER`).

## Trust boundary
Model output is data. Generated code is written into a copy of the benchmark workspace and run by the exec worker in the Phase 3 sandbox (no network, non-root, read-only rootfs, quotas). Only allow-listed benchmark versions can be evaluated (403 `EXECUTION_NOT_PERMITTED`). The eval worker has no Docker access.
Run creation, cancel, requeue and prompt/config creation require the operator token.

## Scoring
Deterministic: configurable weighted assertions (`format_valid`, `tests_pass_ratio`, `all_tests_pass`, `max_code_chars`, `response_contains`, `response_not_contains`, `defines_symbol`) give `final_score`. Rubric: automated criteria are scored from tests mapped by `verifier_ref`; manual criteria are reported as unscored, with coverage.
The optional LLM judge is stored separately (`trial.judge`, marked *subjective*), is advisory, and never enters `final_score`.
Prompts and configs are immutable and versioned (content hash).

## Failure classification
Categories: passed, assertion_failure, implementation_failure, instruction_following, invalid_format, benchmark_defect, provider_error, infrastructure_error, timeout, resource_limit, inconclusive. Each carries evidence and a confidence value. Categories describe observable behaviour; the system does not infer a specific reasoning failure and falls back to *inconclusive* when evidence is insufficient.

## Trace explorer
Stored per trial: request messages and parameters, response text and metadata, parse result, execution outcome, assertion/rubric decisions, classification evidence, usage, latency, cost. Hidden model reasoning is not available and is not claimed. Filter by model/task/category/status/text; side-by-side comparison with response diff; JSON report (`evalforge.evaluation-report/1`).
Missing usage is reported as missing (never zero-filled); cost is `n/a` for mock results and flagged partial when some trials are unpriced (`LLM_PRICING_JSON`).

## API (`/api/v1/evaluations`)
GET `/providers`, `/prompts`, `/configs`, `/runs`, `/runs/{id}`, `/runs/{id}/summary`, `/runs/{id}/trials`, `/trials/{id}`, `/trials/{a}/compare/{b}`, `/runs/{id}/report`.
POST (operator token) `/prompts`, `/configs`, `/runs`, `/runs/{id}/cancel`, `/runs/{id}/requeue`.

## Limitations
- Only allow-listed synthetic benchmarks can be evaluated; Python `solution.py` tasks only.
- Real-provider adapters are verified against mocked HTTP contracts, not live services.
- Classification is rule-based; confidence is a heuristic, not a calibrated probability.
- Cost depends on operator-supplied pricing.
