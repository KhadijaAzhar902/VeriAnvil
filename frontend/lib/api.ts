import { DEMO, DISABLED, demoGet, demoUrl } from "./demo";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type CountItem = { key: string; count: number };
export type Verdict = "GO" | "NO-GO" | "REVIEW";
export type RuntimeVerdict = "PASS" | "FAIL" | "INCONCLUSIVE";

export type Run = {
  id: string; benchmark_id: string; version_id: string | null; kind: string; status: string;
  verdict: Verdict | null; ruleset_version: string | null; attempts: number; error: string | null;
  progress_total: number; progress_done: number; model_provider: string | null; model_name: string | null;
  created_at: string; started_at: string | null; finished_at: string | null;
  benchmark_name: string | null; version_label: string | null;
  summary: {
    verdict?: { value: Verdict; policy_version: string; reasons: string[] };
    counts?: { total: number; by_severity: Record<string, number>; by_category: Record<string, number>; by_confidence: Record<string, number> };
    rules_executed?: number; rule_errors?: { rule_id: string; error: string }[];
    coverage?: { requirements_total: number; requirements_annotated: number; ratio: number | null; note: string };
    tasks_total?: number; tasks_analyzed?: number;
  };
};
export type Overview = {
  benchmarks: number; versions: number; tasks: number; runs: number; findings: number; execution_results: number;
  runs_by_status: CountItem[]; findings_by_severity: CountItem[]; findings_by_category: CountItem[];
  findings_by_confidence: CountItem[]; verdicts: CountItem[]; top_rules: CountItem[]; recent_runs: Run[];
  runtime_verdicts: CountItem[]; job_outcomes: CountItem[];
};
export type Version = {
  id: string; benchmark_id: string; version: string; sha256: string; size_bytes: number; uncompressed_bytes: number;
  file_count: number; task_count: number; original_filename: string; schema_version: string | null;
  verdict: Verdict | null; runtime_verdict: RuntimeVerdict | null; created_at: string; latest_run_id: string | null; latest_run_status: string | null;
  latest_runtime_run_id: string | null; latest_runtime_run_status: string | null; executable: boolean; execution_block_reason: string | null;
};
export type Benchmark = {
  id: string; slug: string | null; name: string; version: string; description: string; source: string;
  verdict: Verdict | null; runtime_verdict: RuntimeVerdict | null; created_at: string; task_count: number; run_count: number; version_count: number;
};
export type BenchmarkDetail = Benchmark & { versions: Version[] };
export type Task = { id: string; slug: string; title: string; instructions: string; environment: Record<string, unknown>; version_id: string | null };
export type Finding = {
  id: string; run_id: string; task_slug: string | null; rule_id: string; category: string; severity: string;
  confidence: "confirmed" | "heuristic"; title: string; message: string; file_path: string | null;
  evidence: Record<string, unknown>; remediation: string; fingerprint: string; created_at: string;
};
export type FindingPage = { total: number; items: Finding[] };
export type RuleMeta = {
  id: string; title: string; category: string; severity: string; confidence: string; description: string; remediation: string; version: number;
};
export type RuntimeRuleMeta = { id: string; title: string; severity: string; category: string; description: string; remediation: string };
export type RuleCatalogue = { ruleset_version: string; verdict_policy: string; rules: RuleMeta[]; runtime_rules: RuntimeRuleMeta[] };
export type Health = { status: string; checks: Record<string, string>; version?: string };
export type Violation = { code: string; message: string; path: string | null };
export type UploadResult = { benchmark: Benchmark; version: Version; run: Run | null; deduplicated: boolean; enqueued: boolean };

export class ApiError extends Error {
  constructor(public status: number, message: string, public violations: Violation[] = []) { super(message); }
}

async function toError(r: Response, path: string): Promise<ApiError> {
  let violations: Violation[] = [];
  let message = `${r.status} ${path}`;
  try {
    const j = await r.json();
    const d = j.detail;
    if (d?.violations) { violations = d.violations; message = violations.map((v) => v.message).join("; "); }
    else if (typeof d === "string") message = d;
  } catch { /* non-JSON error body */ }
  return new ApiError(r.status, message, violations);
}

export async function get<T>(path: string): Promise<T> {
  if (DEMO) return demoGet<T>(path);
  const r = await fetch(`${API_URL}${path}`, { cache: "no-store" });
  if (!r.ok) throw await toError(r, path);
  return r.json();
}

export async function post<T>(path: string, body?: unknown): Promise<T> {
  if (DEMO) throw new ApiError(403, DISABLED);
  const r = await fetch(`${API_URL}${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) throw await toError(r, path);
  return r.json();
}

/** Upload with progress. Rejects with ApiError carrying structured violations on 4xx. */
export function uploadPackage(file: File, onProgress: (pct: number) => void): Promise<UploadResult> {
  if (DEMO) return Promise.reject(new ApiError(403, DISABLED));
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_URL}/api/v1/packages`);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    xhr.onerror = () => reject(new ApiError(0, "Network error: the API is unreachable"));
    xhr.onload = () => {
      let body: { detail?: { violations?: Violation[] } } | null = null;
      try { body = JSON.parse(xhr.responseText); } catch { /* ignore */ }
      if (xhr.status >= 200 && xhr.status < 300) return resolve(body as unknown as UploadResult);
      const v: Violation[] = body?.detail?.violations ?? [];
      reject(new ApiError(xhr.status, v.map((x) => x.message).join("; ") || `HTTP ${xhr.status}`, v));
    };
    const fd = new FormData();
    fd.append("file", file);
    xhr.send(fd);
  });
}

export async function getHealth(): Promise<Health> {
  if (DEMO) return demoGet<Health>("/health/ready");
  const r = await fetch(`${API_URL}/health/ready`, { cache: "no-store" });
  const j = await r.json();
  return r.ok ? j : j.detail;
}

export const reportUrl = (runId: string, download = true) => DEMO ? demoUrl(`/api/v1/runs/${runId}/report`) : `${API_URL}/api/v1/runs/${runId}/report${download ? "?download=true" : ""}`;

// ---- Phase 3: sandboxed execution ---------------------------------------------------------------------------
export type TaskVerdictDetail = {
  verdict: RuntimeVerdict; preflight_problems?: string[]; valid_rejected_controls?: number;
  oracle?: { outcomes: string[]; consistent: boolean };
  controls?: Record<string, { state: string; outcomes: string[]; digests: string[]; failed_tests?: string[]; expected?: string[] }>;
};
export type ExecRun = Omit<Run, "verdict" | "summary"> & {
  verdict: RuntimeVerdict | null; static_verdict: Verdict | null; version_sha256: string | null;
  summary: { verdict?: { value: RuntimeVerdict; explanation: string; policy: string; disclaimer: string };
    tasks?: Record<string, TaskVerdictDetail>; counts?: Record<string, number>; jobs?: number; job_outcomes?: Record<string, number> };
  config: { repeats: number; runtime_image: string; tasks: Record<string, { controls: string[]; problems: string[]; limits: { timeout_s: number; memory_mb: number; cpus: number } }> };
  created?: boolean; enqueued?: number;
};
export type ExecTest = { nodeid: string; outcome: string; phase: string; duration_s: number; message: string; detail: string };
export type ExecJob = {
  id: string; run_id: string; task_slug: string; phase: string; control_id: string; repeat_index: number; status: string; outcome: string | null;
  attempts: number; exit_code: number | null; duration_ms: number | null; peak_memory_mb: number | null; oom_killed: boolean; timed_out: boolean;
  started_at: string | null; finished_at: string | null; created_at: string; result_digest: string | null;
  summary: Record<string, unknown> & { passed?: number; failed?: number; skipped?: number; error?: number; total?: number; collection_errors?: { nodeid: string; message: string }[]; stdout_truncated?: boolean; stderr_truncated?: boolean; packages?: Record<string, string> };
  error: string | null; worker: string | null; image: string | null;
};
export type ExecJobDetail = ExecJob & {
  tests: ExecTest[]; stdout_tail: string; stderr_tail: string; container_id: string | null; image_id: string | null;
  sandbox: { hardening?: Record<string, unknown>; limits?: { timeout_s: number; memory_mb: number; cpus: number }; peak_rss_mb?: number | null; peak_rss_source?: string };
};
export type ExecStatus = {
  enabled: boolean; control_configured: boolean; runtime_image: string; capacity: { slots: number; cpu_milli: number; mem_mb: number };
  in_use: { slots: number; cpu_milli: number; mem_mb: number } | null; workers: string[]; trusted_packages: number; untrusted_execution: string;
  limits: Record<string, number>;
};

const TOKEN_KEY = "verianvil.operatorToken";
const LEGACY_TOKEN_KEY = "evalforge.operatorToken"; // read so tokens saved before the rename keep working
export const getOperatorToken = () => (typeof window === "undefined" ? "" : window.localStorage.getItem(TOKEN_KEY) ?? window.localStorage.getItem(LEGACY_TOKEN_KEY) ?? "");
export const setOperatorToken = (t: string) => (t ? window.localStorage.setItem(TOKEN_KEY, t) : [TOKEN_KEY, LEGACY_TOKEN_KEY].forEach((k) => window.localStorage.removeItem(k)));

/** Execution-control POST. The operator token lives only in this browser's localStorage; it is never part of the built bundle. */
export async function execPost<T>(path: string, body?: unknown): Promise<T> {
  if (DEMO) throw new ApiError(403, DISABLED);
  const token = getOperatorToken();
  const r = await fetch(`${API_URL}/api/v1/execution${path}`, {
    method: "POST", headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) {
    let m = `${r.status}`;
    try { const j = await r.json(); m = j.detail?.message ?? (typeof j.detail === "string" ? j.detail : m); } catch { /* ignore */ }
    throw new ApiError(r.status, m);
  }
  return r.json();
}
export const execReportUrl = (runId: string) => DEMO ? demoUrl(`/api/v1/execution/runs/${runId}/report`) : `${API_URL}/api/v1/execution/runs/${runId}/report?download=true`;

// ---- Phase 4: LLM evaluation ---------------------------------------------------------------------------------
export type Provider = {
  id: string; label: string; configured: boolean; billable: boolean; simulated: boolean; local: boolean; available: boolean;
  blocked_reason: string | null; suggested_models: string[]; model_notes?: Record<string, string>;
};
export type ProvidersResp = { providers: Provider[]; billable_enabled: boolean; note: string };
export type PromptTpl = { id: string; name: string; version: number; response_format: string; description: string; content_hash: string; builtin?: boolean };
export type EvalRun = Omit<Run, "verdict" | "summary"> & {
  verdict: null; summary: Record<string, unknown>; contains_mock_results: boolean; trial_counts: Record<string, number>; enqueued?: number;
  config: { eval: { models: { provider: string; model: string; params: Record<string, number> }[]; trials: number; tasks: string[] | null; prompt: { name: string; version: number };
    judge: { provider: string; model: string } | null; timeout_s: number; max_retries: number }; prompt: { name: string; version: number; hash: string; format: string };
    skipped_tasks: Record<string, string> | null; approved_billable: boolean };
};
export type Latency = { mean: number | null; p50: number | null; p95: number | null; n: number };
export type ModelAgg = {
  model_key: string; provider: string; model: string; is_mock: boolean; n_trials: number; n_done: number; n_scored: number; n_provider_failures: number;
  mean_score: number | null; score_stdev: number | null; pass_rate: number | null; mean_rubric_score: number | null; inconsistent_tasks: string[];
  tasks: Record<string, { mean: number; min: number; max: number; n: number; inconsistent: boolean; categories: string[] }>;
  failure_distribution: Record<string, number>; latency_ms: Latency;
  tokens: { input: number; output: number; trials_with_usage: number; trials_missing_usage: number };
  cost_usd: { total: number | null; complete: boolean; simulated: boolean };
  judge: { mean_score: number | null; n: number; subjective: true } | null;
};
export type EvalSummary = { models: ModelAgg[]; tasks: string[]; contains_mock_results: boolean; run_status: string };
export type TrialLight = {
  id: string; run_id: string; task_slug: string; model_key: string; provider: string; model: string; is_mock: boolean; trial_index: number; status: string;
  final_score: number | null; category: string | null; confidence: number | null; latency_ms: number | null;
  usage: { input_tokens: number; output_tokens: number; total: number } | null; cost_usd: number | null; judge_status: string | null; judge_score: number | null; exec_outcome: string | null;
};
export type Assertion = { id: string; type: string; score: number; weight: number; passed: boolean; detail: string };
export type RubricCriterion = { id: string; kind: string; basis: string; score: number | null; weight: number; description: string };
export type TrialDetail = TrialLight & {
  params: Record<string, number>; request: { prompt: string; messages: { role: string; content: string }[]; json_mode: boolean; parameters: Record<string, number> };
  response_text: string | null; response_meta: Record<string, unknown>; parse: { ok: boolean; errors: string[]; format: string; lenient: boolean; code_chars: number; notes: string | null } | null;
  extracted_code: string | null;
  score: { kind: string; score: number; assertions: Assertion[]; rubric: { score: number | null; coverage: number; criteria: RubricCriterion[] }; execution: { outcome: string; passed?: number; failed?: number; total?: number } | null } | null;
  classification: { category: string; label: string; summary: string; confidence: number; evidence: Record<string, unknown>[] } | null;
  judge: { status: string; subjective: boolean; score?: number | null; note?: string; error?: string; criteria?: { id: string; score: number; rationale?: string }[]; model?: string } | null;
  error: string | null; attempts: number; worker: string | null; exec_job_id: string | null; observability_note: string;
};
export type TrialCompare = { a: TrialDetail; b: TrialDetail; same_task: boolean; score_delta: number | null; response_diff: string[]; category_a: string | null; category_b: string | null };

export async function evalPost<T>(path: string, body?: unknown): Promise<T> {
  if (DEMO) throw new ApiError(403, DISABLED);
  const token = getOperatorToken();
  const r = await fetch(`${API_URL}/api/v1/evaluations${path}`, {
    method: "POST", headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) {
    let m = `${r.status}`;
    try {
      const j = await r.json();
      m = j.detail?.message ?? (j.detail?.errors ? j.detail.errors.join("; ") : typeof j.detail === "string" ? j.detail : m);
    } catch { /* ignore */ }
    throw new ApiError(r.status, m);
  }
  return r.json();
}
export const evalReportUrl = (runId: string) => DEMO ? demoUrl(`/api/v1/evaluations/runs/${runId}/report`) : `${API_URL}/api/v1/evaluations/runs/${runId}/report?download=true`;

export const CATEGORY_LABEL: Record<string, string> = {
  passed: "Passed", assertion_failure: "Failed assertions", implementation_failure: "Implementation failure", instruction_following: "Instruction following",
  invalid_format: "Invalid format", benchmark_defect: "Benchmark / verifier defect", provider_error: "Provider error", infrastructure_error: "Infrastructure error",
  timeout: "Timeout", resource_limit: "Resource limit", inconclusive: "Inconclusive",
};

// ---- Phase 5: regression intelligence, quality gates, analytics ---------------------------------------------------
export async function opPost<T>(path: string, body?: unknown): Promise<T> {
  if (DEMO) throw new ApiError(403, DISABLED);
  const token = getOperatorToken();
  const r = await fetch(`${API_URL}/api/v1${path}`, {
    method: "POST", headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) {
    let m = `${r.status}`;
    try {
      const j = await r.json();
      m = j.detail?.message ?? (j.detail?.errors ? j.detail.errors.join("; ") : typeof j.detail === "string" ? j.detail : m);
    } catch { /* ignore */ }
    throw new ApiError(r.status, m);
  }
  return r.json();
}
export const api = (path: string) => DEMO ? demoUrl(`/api/v1${path}`) : `${API_URL}/api/v1${path}`;

export type DiffFinding = { fingerprint: string; rule_id: string; severity: string; category: string; confidence: string; task: string | null; file: string | null; title: string; message: string; remediation: string;
  from_severity?: string; to_severity?: string; direction?: "escalated" | "reduced" };
export type VersionDiff = {
  base: { id: string; version: string; sha256: string; qc_run_id: string | null }; candidate: { id: string; version: string; sha256: string; qc_run_id: string | null };
  identical_content: boolean; counts: Record<"new" | "resolved" | "unchanged" | "severity_changed", number>;
  findings: Record<"new" | "resolved" | "unchanged" | "severity_changed", DiffFinding[]>;
  static_verdict: { from: string | null; to: string | null };
  manifest: { field: string; from: unknown; to: unknown }[];
  tasks: { added: string[]; removed: string[]; unchanged: string[]; changed: { task: string; changed: string[]; rubric: { criterion: string; change: string; weight?: number; from?: number; to?: number }[] }[] };
  runtime: { verdict: { from: string | null; to: string | null }; tasks: { task: string; from: string | null; to: string | null; changed: boolean }[] };
  missing: string[]; impact: { level: "blocking" | "attention" | "positive" | "info"; text: string; evidence: unknown[] }[];
};
export type Baseline = { id: string; name: string; benchmark_id: string; version_id: string | null; run_id: string | null; is_default: boolean; note: string; created_at: string; content_hash: string;
  version: string | null; models: { key: string; provider: string; model: string; is_mock: boolean }[]; trials: number; scored_trials: number; contains_mock: boolean; immutable: boolean };
export type SideStats = { n_scored: number; n_excluded: number; excluded_by_category: Record<string, number>; n_missing: number; mean: number | null; min: number | null; max: number | null; stdev: number | null; range: number | null; passed: number };
export type TaskRow = { task: string; status: string; reason: string | null; base: SideStats | null; candidate: SideStats | null; delta: number | null; inconsistent?: boolean; within_noise?: boolean; confidence?: "high" | "low" };
export type MetricCmp = { metric: string; base: number | null; candidate: number | null; threshold: number | null; delta: number | null; pct_change: number | null; breach: boolean | null; status: string; reason: string | null; note?: string };
export type PairCmp = { base_model: string; candidate_model: string; matched_by: string; provider: string; model: string; is_mock: boolean; comparable: boolean; reason: string | null;
  tasks: TaskRow[]; metrics: MetricCmp[]; summary: Record<string, number | string[]> & { metric_breaches?: string[]; inconsistent_tasks?: string[] } };
export type RegressionResult = {
  id?: string; verdict: "regression" | "no_regression" | "inconclusive" | "incomparable"; reason?: string; thresholds: Record<string, number>; contains_mock: boolean;
  compatibility: { comparable: boolean; blocking: string[]; notes: string[]; differs: string[] };
  base: { run_id: string | null; version: string | null; prompt: { name: string; version: number } | null; trials_per_task: number | null };
  candidate: { run_id: string | null; version: string | null; prompt: { name: string; version: number } | null; trials_per_task: number | null };
  pairs: PairCmp[]; unmatched_base: string[]; unmatched_candidate: string[]; notes: string[];
  summary: { regressions: number; improvements: number; compared_tasks: number; metric_breaches?: number; insufficient_samples?: number; incomparable_pairs?: number };
};
export type RegressionListItem = { id: string; created_at: string; benchmark_id: string; candidate_run_id: string | null; baseline_id: string | null; comparable: boolean; regressions: number; improvements: number; verdict: string; contains_mock: boolean };
export type Policy = { id: string; name: string; version: number; config: Record<string, Record<string, unknown>>; content_hash: string; created_at: string };
export type GateCheck = { id: string; group: string; status: "PASS" | "FAIL" | "INCONCLUSIVE"; observed: unknown; threshold: unknown; message: string; evidence: unknown[] };
export type GateResult = { id?: string; decision: "PASS" | "FAIL" | "INCONCLUSIVE"; counts: Record<string, number>; checks: GateCheck[]; summary: string; policy: { name: string; version: number | null; hash: string | null };
  version: { id: string; version: string; sha256: string }; eval_run_id: string | null; baseline_id: string | null; contains_mock: boolean; regression_verdict: string | null };
export type GateListItem = { id: string; created_at: string; decision: string; policy: string; policy_version: number | null; version: { version: string } | null; counts: Record<string, number>; summary: string; contains_mock: boolean };
export type AnalyticsFilters = { benchmark_id?: string; version_id?: string; provider?: string; model?: string; date_from?: string; date_to?: string };
export type ModelPoint = { run_id: string; at: string; params: Record<string, number>; n_trials: number; n_completed: number; n_scored: number; mean_score: number | null; pass_rate: number | null;
  latency_p50_ms: number | null; latency_p95_ms: number | null; tokens_in: number; tokens_out: number; trials_missing_usage: number };
export type Analytics = {
  filters: Record<string, string | null>; generated_at: string;
  quality: { points: { benchmark_id: string; benchmark: string; version_id: string; version: string; at: string; tasks: number; static_verdict: string | null; findings: Record<string, number> | null; findings_total: number | null; runtime_verdict: string | null }[] };
  models: { series: { key: string; provider: string; model: string; is_mock: boolean; points: ModelPoint[] }[] };
  failures: { total: Record<string, number>; by_model: Record<string, Record<string, number>>; by_day: Record<string, Record<string, number>>; trials_considered: number };
  regressions: { comparisons: { report_id: string; at: string; comparable: boolean; regressions: number; improvements: number; verdict: string }[]; total: number; with_regression: number; incomparable: number; gate_decisions: Record<string, number>;
    gates: { check_id: string; at: string; decision: string; policy: string; policy_version: number | null }[] };
  findings: { benchmarks: { benchmark_id: string; benchmark: string; steps: { from: string; to: string; at: string; new: number; resolved: number; unchanged: number; severity_changed: number; open_after: number; resolved_rules: string[]; new_rules: string[] }[] }[] };
  resources: { evaluations: { run_id: string; at: string; wall_clock_s: number | null; trials: number; trials_per_minute: number | null; sandbox_jobs: number; sandbox_time_s: number | null; sandbox_peak_memory_mb: number | null; model_latency_total_s: number; tokens_in: number; tokens_out: number; contains_mock: boolean }[];
    validations: { run_id: string; at: string; wall_clock_s: number | null; jobs: number; sandbox_time_s: number; peak_memory_mb: number | null }[] };
  configs: { configs: (ModelPoint & { provider: string; model: string; params: Record<string, number>; prompt: string; is_mock: boolean; runs: number })[] };
};
export type EvalStatus = { runs_by_status: Record<string, number>; runs_total: number; trials_by_category: Record<string, number>; completed_trials: { mock: number; real: number }; workers: string[];
  billable_enabled: boolean; model_code_exec_providers: string[]; providers: { id: string; available: boolean; billable: boolean; simulated: boolean }[];
  latest_run: { id: string; status: string; created_at: string; contains_mock: boolean } | null };
export const qs = (o: Record<string, string | undefined>) => { const p = new URLSearchParams(Object.entries(o).filter(([, v]) => v) as [string, string][]); const s = p.toString(); return s ? `?${s}` : ""; };
