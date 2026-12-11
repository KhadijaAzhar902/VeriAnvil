export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type CountItem = { key: string; count: number };
export type Verdict = "GO" | "NO-GO" | "REVIEW";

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
};
export type Version = {
  id: string; benchmark_id: string; version: string; sha256: string; size_bytes: number; uncompressed_bytes: number;
  file_count: number; task_count: number; original_filename: string; schema_version: string | null;
  verdict: Verdict | null; created_at: string; latest_run_id: string | null; latest_run_status: string | null;
};
export type Benchmark = {
  id: string; slug: string | null; name: string; version: string; description: string; source: string;
  verdict: Verdict | null; created_at: string; task_count: number; run_count: number; version_count: number;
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
export type RuleCatalogue = { ruleset_version: string; verdict_policy: string; rules: RuleMeta[] };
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
