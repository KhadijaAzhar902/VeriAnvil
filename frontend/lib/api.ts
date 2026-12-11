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
  const r = await fetch(`${API_URL}${path}`, { cache: "no-store" });
  if (!r.ok) throw await toError(r, path);
  return r.json();
}

export async function post<T>(path: string, body?: unknown): Promise<T> {
  const r = await fetch(`${API_URL}${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) throw await toError(r, path);
  return r.json();
}

/** Upload with progress. Rejects with ApiError carrying structured violations on 4xx. */
export function uploadPackage(file: File, onProgress: (pct: number) => void): Promise<UploadResult> {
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
  const r = await fetch(`${API_URL}/health/ready`, { cache: "no-store" });
  const j = await r.json();
  return r.ok ? j : j.detail;
}

export const reportUrl = (runId: string, download = true) => `${API_URL}/api/v1/runs/${runId}/report${download ? "?download=true" : ""}`;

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

const TOKEN_KEY = "evalforge.operatorToken";
export const getOperatorToken = () => (typeof window === "undefined" ? "" : window.localStorage.getItem(TOKEN_KEY) ?? "");
export const setOperatorToken = (t: string) => (t ? window.localStorage.setItem(TOKEN_KEY, t) : window.localStorage.removeItem(TOKEN_KEY));

/** Execution-control POST. The operator token lives only in this browser's localStorage; it is never part of the built bundle. */
export async function execPost<T>(path: string, body?: unknown): Promise<T> {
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
export const execReportUrl = (runId: string) => `${API_URL}/api/v1/execution/runs/${runId}/report?download=true`;
