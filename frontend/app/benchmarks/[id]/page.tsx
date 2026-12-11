"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { get, post, type BenchmarkDetail, type Run, type Task } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Empty, ErrorBanner, PageHeader, Panel, Status, Td, Th, VerdictBadge, bytes, fmt } from "@/components/ui";

const DOT: Record<string, string> = { GO: "bg-emerald-500", REVIEW: "bg-amber-400", "NO-GO": "bg-red-500" };

export default function BenchmarkPage() {
  const { id } = useParams<{ id: string }>();
  const { data, error, reload } = useApi(() => get<BenchmarkDetail>(`/api/v1/benchmarks/${id}`), (d) => (d?.versions.some((v) => v.latest_run_status === "queued" || v.latest_run_status === "running") ? 1500 : 0), [id]);
  const [sel, setSel] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const versionId = sel ?? data?.versions[0]?.id ?? null;
  const tasks = useApi(() => (versionId ? get<Task[]>(`/api/v1/benchmarks/${id}/tasks?version_id=${versionId}`) : Promise.resolve([])), 0, [id, versionId]);
  const runs = useApi(() => get<Run[]>(`/api/v1/runs?benchmark_id=${id}&limit=20`), 0, [id, data?.versions.length, data?.versions.map((v) => v.latest_run_status).join()]);

  async function runQc(vid: string) {
    try { const r = await post<Run>("/api/v1/runs", { version_id: vid, kind: "qc" }); setMsg(null); reload(); window.location.assign(`/runs/${r.id}`); }
    catch (e) { setMsg((e as Error).message); }
  }

  if (error) return <ErrorBanner error={error} />;
  if (!data) return <PageHeader title="Benchmark" sub="Loading…" />;
  const timeline = [...data.versions].reverse();

  return (
    <>
      <PageHeader title={<>{data.name} <span className="font-mono text-sm text-muted">{data.slug}</span></>} sub={data.description || "No description"}>
        <div className="flex items-center gap-3"><span className="text-xs text-muted">latest verdict</span><VerdictBadge value={data.verdict} size="lg" /></div>
      </PageHeader>
      <div className="space-y-4 p-4 md:p-8">
        {msg && <p role="alert" className="text-red-300">Request failed: {msg}</p>}

        <Panel title="Version history">
          {data.versions.length === 0 ? <Empty>This benchmark has no uploaded package versions (created via the legacy JSON API).</Empty> : (
            <>
              <div className="flex items-center gap-1.5 border-b border-line px-4 py-3" aria-label="Verdict history, oldest to newest">
                {timeline.map((v, i) => (
                  <div key={v.id} className="flex items-center gap-1.5">
                    {i > 0 && <span className="h-px w-6 bg-line" />}
                    <button onClick={() => setSel(v.id)} title={`${v.version}: ${v.verdict ?? "not QC'd"}`} aria-label={`${v.version} ${v.verdict ?? "pending"}`}
                      className={`h-3 w-3 rounded-full ring-offset-2 ring-offset-panel transition-all ${DOT[v.verdict ?? ""] ?? "bg-zinc-600"} ${v.id === versionId ? "ring-2 ring-accent" : ""}`} />
                  </div>
                ))}
                <span className="ml-3 text-xs text-muted">oldest → newest</span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[52rem]">
                  <thead><tr><Th>Version</Th><Th>SHA-256</Th><Th>Size</Th><Th>Files</Th><Th>Tasks</Th><Th>QC</Th><Th>Static QC</Th><Th>Runtime</Th><Th>Uploaded</Th><Th /></tr></thead>
                  <tbody className="divide-y divide-line">
                    {data.versions.map((v) => (
                      <tr key={v.id} onClick={() => setSel(v.id)} className={`cursor-pointer hover:bg-line/40 ${v.id === versionId ? "bg-line/40" : ""}`}>
                        <Td mono>{v.version}</Td>
                        <Td mono><button title="Copy full SHA-256" onClick={(e) => { e.stopPropagation(); navigator.clipboard?.writeText(v.sha256); }} className="hover:text-accent">{v.sha256.slice(0, 12)}…</button></Td>
                        <Td mono>{bytes(v.size_bytes)}</Td><Td mono>{v.file_count}</Td><Td mono>{v.task_count}</Td>
                        <Td>{v.latest_run_status ? <Status value={v.latest_run_status} /> : <span className="text-muted">none</span>}</Td>
                        <Td><VerdictBadge value={v.verdict} /></Td><Td><VerdictBadge value={v.runtime_verdict} /></Td><Td>{fmt(v.created_at)}</Td>
                        <Td className="whitespace-nowrap text-right">
                          {v.latest_run_id && <Link href={`/runs/${v.latest_run_id}`} onClick={(e) => e.stopPropagation()} className="mr-3 text-accent hover:underline">Open report</Link>}
                          {v.latest_runtime_run_id ? <Link href={`/executions/${v.latest_runtime_run_id}`} onClick={(e) => e.stopPropagation()} className="mr-3 text-accent hover:underline">Runtime</Link>
                            : v.executable ? <Link href="/executions" onClick={(e) => e.stopPropagation()} className="mr-3 text-accent hover:underline" title="Trusted fixture: sandboxed validation available">Validate</Link> : null}
                          {!v.latest_run_id && <button onClick={(e) => { e.stopPropagation(); runQc(v.id); }} className="text-accent hover:underline">Run QC</button>}
                        </Td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </Panel>

        <div className="grid gap-4 lg:grid-cols-2">
          <Panel title={`Tasks in ${data.versions.find((v) => v.id === versionId)?.version ?? "—"}`}>
            {!tasks.data?.length ? <Empty>No tasks extracted for this version.</Empty> : (
              <ul className="divide-y divide-line">
                {tasks.data.map((t) => (
                  <li key={t.id} className="px-4 py-2.5">
                    <div className="flex items-baseline justify-between gap-3"><span className="font-medium">{t.title}</span><span className="font-mono text-xs text-muted">{t.slug}</span></div>
                    <div className="mt-0.5 font-mono text-xs text-muted">{String(t.environment.image ?? "no image")} · {String(t.environment.timeout_s ?? "?")}s · net {String(t.environment.network ?? "?")}</div>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <Panel title="QC run history" className="overflow-x-auto">
            {!runs.data?.length ? <Empty>No runs.</Empty> : (
              <table className="w-full">
                <thead><tr><Th>Run</Th><Th>Version</Th><Th>Status</Th><Th>Verdict</Th></tr></thead>
                <tbody className="divide-y divide-line">
                  {runs.data.map((r) => (
                    <tr key={r.id} className="hover:bg-line/40"><Td mono><Link className="hover:text-accent" href={`/runs/${r.id}`}>{r.id.slice(0, 8)}</Link></Td><Td mono>{r.version_label ?? "—"}</Td><Td><Status value={r.status} /></Td><Td><VerdictBadge value={r.verdict} /></Td></tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>
        </div>
      </div>
    </>
  );
}
