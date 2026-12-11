export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type CountItem = { key: string; count: number };
export type Run = {
  id: string; benchmark_id: string; kind: string; status: string;
  model_provider: string | null; model_name: string | null;
  created_at: string; started_at: string | null; finished_at: string | null;
};
export type Overview = {
  benchmarks: number; tasks: number; runs: number; findings: number; execution_results: number;
  runs_by_status: CountItem[]; findings_by_severity: CountItem[]; findings_by_category: CountItem[];
  recent_runs: Run[];
};
export type Benchmark = {
  id: string; name: string; version: string; description: string; source: string;
  verdict: string | null; created_at: string; task_count: number; run_count: number;
};
export type Finding = {
  id: string; run_id: string; category: string; severity: string; code: string; message: string; created_at: string;
};
export type Health = { status: string; checks: Record<string, string>; version?: string };

export async function get<T>(path: string): Promise<T> {
  const r = await fetch(`${API_URL}${path}`, { cache: "no-store" });
  if (!r.ok) throw new Error(`${r.status} ${path}`);
  return r.json();
}

export async function post<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(`${API_URL}${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${r.status} ${path}`);
  return r.json();
}

/** Readiness returns 503 with a body when degraded; surface that body instead of throwing. */
export async function getHealth(): Promise<Health> {
  const r = await fetch(`${API_URL}/health/ready`, { cache: "no-store" });
  const j = await r.json();
  return r.ok ? j : j.detail;
}
