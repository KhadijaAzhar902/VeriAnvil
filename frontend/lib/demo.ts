// Public demo mode (NEXT_PUBLIC_DEMO=1): a static, read-only build fed by JSON snapshots of synthetic data in
// public/demo. There is no backend, so nothing can be uploaded, executed or billed. See docs/DEMO.md.
export const DEMO = process.env.NEXT_PUBLIC_DEMO === "1";
export const BASE = process.env.NEXT_PUBLIC_BASE_PATH ?? "";
export const DISABLED = "Disabled in the public demo: it is a read-only snapshot with no backend.";

/** File name for an API path. Must match `key()` in scripts/demo_snapshot.py. */
export function demoKey(path: string): string {
  const format = /[?&]format=(json|html|csv)/.exec(path)?.[1] ?? "json";
  return path.replace(/^\/(api\/v1\/)?/, "").replace(/[^A-Za-z0-9-]+/g, "_") + "." + format;
}
export const demoUrl = (path: string) => `${BASE}/demo/${demoKey(path)}`;

type Row = Record<string, unknown>;
async function load<T>(path: string): Promise<T> {
  const r = await fetch(demoUrl(path));
  if (!r.ok) throw new Error("This view or filter is not part of the demo snapshot.");
  return r.json();
}
const has = (q: string, ...values: unknown[]) => values.some((v) => String(v ?? "").toLowerCase().includes(q));
const matches = (row: Row, key: string, wanted: string[]) => wanted.length === 0 || wanted.includes(String(row[key]));

/** GET against the snapshot, applying the filters the real API would apply on the server. */
export async function demoGet<T>(path: string): Promise<T> {
  const [route, query = ""] = path.split("?");
  const p = new URLSearchParams(query);
  const q = (p.get("q") ?? "").toLowerCase();

  if (/^\/api\/v1\/runs\/[^/]+\/findings$/.test(route)) {
    const all = await load<{ items: Row[] }>(route);
    const items = all.items.filter((f) => matches(f, "severity", p.getAll("severity")) && matches(f, "category", p.getAll("category"))
      && matches(f, "confidence", p.getAll("confidence")) && matches(f, "rule_id", p.getAll("rule_id")) && matches(f, "task_slug", p.getAll("task"))
      && (!q || has(q, f.message, f.rule_id, f.file_path)));
    return { total: items.length, items } as T;
  }
  if (/^\/api\/v1\/evaluations\/runs\/[^/]+\/trials$/.test(route)) {
    const all = await load<{ items: Row[] }>(route);
    let items = all.items.filter((t) => matches(t, "model_key", p.getAll("model_key")) && matches(t, "task_slug", p.getAll("task"))
      && matches(t, "status", p.getAll("status")) && matches(t, "category", p.getAll("category")));
    if (q) {
      // the API also searches response text, which only the trial detail snapshots carry
      const text = await Promise.all(items.map((t) => load<{ response_text: string | null }>(`/api/v1/evaluations/trials/${t.id}`)));
      items = items.filter((t, i) => has(q, t.task_slug, t.model, text[i].response_text));
    }
    return { total: items.length, items } as T;
  }
  const pair = /^\/api\/v1\/evaluations\/trials\/([^/]+)\/compare\/([^/]+)$/.exec(route);
  if (pair) {
    const [a, b] = await Promise.all([pair[1], pair[2]].map((id) => load<Row & { response_text: string | null; final_score: number | null }>(`/api/v1/evaluations/trials/${id}`)));
    const delta = a.final_score === null || b.final_score === null ? null : Math.round((b.final_score - a.final_score) * 1e4) / 1e4;
    return { a, b, same_task: a.task_slug === b.task_slug && a.run_id === b.run_id, score_delta: delta, response_diff: lineDiff(a.response_text ?? "", b.response_text ?? ""), category_a: a.category, category_b: b.category } as T;
  }
  return load<T>(path);
}

/** Minimal unified-style line diff (longest common subsequence). */
function lineDiff(a: string, b: string): string[] {
  const x = a.split("\n").slice(0, 300), y = b.split("\n").slice(0, 300);
  if (a === b) return [];
  const n = Array.from({ length: x.length + 1 }, () => new Array<number>(y.length + 1).fill(0));
  for (let i = x.length - 1; i >= 0; i--) for (let j = y.length - 1; j >= 0; j--) n[i][j] = x[i] === y[j] ? n[i + 1][j + 1] + 1 : Math.max(n[i + 1][j], n[i][j + 1]);
  const out = ["--- a", "+++ b"];
  for (let i = 0, j = 0; i < x.length || j < y.length;) {
    if (i < x.length && j < y.length && x[i] === y[j]) { out.push(" " + x[i]); i++; j++; }
    else if (j < y.length && (i === x.length || n[i][j + 1] >= n[i + 1][j])) out.push("+" + y[j++]);
    else out.push("-" + x[i++]);
  }
  return out;
}
