"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError, execPost, get, type Benchmark, type BenchmarkDetail, type ExecRun, type ExecStatus } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import OperatorToken from "@/components/OperatorToken";
import { Btn, Empty, ErrorBanner, PageHeader, Panel, Status, Td, Th, VerdictBadge, fmt } from "@/components/ui";

function Meter({ label, used, max, unit = "" }: { label: string; used: number; max: number; unit?: string }) {
  const pct = max ? Math.min(100, (used / max) * 100) : 0;
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs"><span className="text-muted">{label}</span><span className="font-mono">{used}{unit} / {max}{unit}</span></div>
      <div className="h-1 rounded bg-line"><div className="grow h-1 rounded bg-accent" style={{ width: `${pct}%` }} /></div>
    </div>
  );
}

function StartPanel({ onStarted }: { onStarted?: (id: string) => void }) {
  const router = useRouter();
  const cands = useApi(async () => {
    const bms = await get<Benchmark[]>("/api/v1/benchmarks?limit=200");
    const full = await Promise.all(bms.map((b) => get<BenchmarkDetail>(`/api/v1/benchmarks/${b.id}`)));
    return full.flatMap((b) => b.versions.map((v) => ({ ...v, name: b.name })));
  });
  const [sel, setSel] = useState("");
  const [repeats, setRepeats] = useState(3);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const list = cands.data ?? [];
  const chosen = list.find((v) => v.id === sel);
  async function start() {
    setBusy(true); setErr(null);
    try {
      const r = await execPost<ExecRun>("/runs", { version_id: sel, repeats });
      onStarted?.(r.id); router.push(`/executions/${r.id}`);
    } catch (e) { setErr(e instanceof ApiError && e.status === 401 ? "Operator token missing or wrong." : (e as Error).message); }
    finally { setBusy(false); }
  }
  return (
    <Panel title="Start runtime validation">
      <div className="space-y-3 p-4">
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1 text-xs text-muted">Package version
            <select value={sel} onChange={(e) => setSel(e.target.value)} className="w-80 max-w-full rounded border border-line bg-bg px-2 py-1.5 text-fg">
              <option value="">Select a version…</option>
              {list.map((v) => <option key={v.id} value={v.id}>{v.name} @ {v.version}{v.executable ? "" : "  (not executable)"}</option>)}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted">Repeats
            <input type="number" min={1} max={20} value={repeats} onChange={(e) => setRepeats(Math.max(1, Math.min(20, Number(e.target.value) || 1)))}
              className="w-20 rounded border border-line bg-bg px-2 py-1.5 font-mono text-fg" />
          </label>
          <Btn variant="primary" onClick={start} disabled={!sel || !chosen?.executable || busy}>{busy ? "Starting…" : "Run oracle validation"}</Btn>
        </div>
        {chosen && !chosen.executable && <p className="text-xs text-amber-300" role="note">{chosen.execution_block_reason}</p>}
        {err && <p role="alert" className="text-xs text-red-300">{err}</p>}
        <p className="text-xs text-muted">Only allow-listed original synthetic fixtures can execute. Uploaded packages are analysed statically and never run.</p>
      </div>
    </Panel>
  );
}

export default function ExecutionsPage() {
  const status = useApi(() => get<ExecStatus>("/api/v1/execution/status"), 4000);
  const runs = useApi(() => get<ExecRun[]>("/api/v1/execution/runs?limit=100"), (d) => (d?.some((r) => r.status === "queued" || r.status === "running") ? 1500 : 6000));
  const [, setHasToken] = useState(false);
  if (runs.error && !runs.data) return <ErrorBanner error={runs.error} />;
  const st = status.data;
  return (
    <>
      <PageHeader title="Executions" sub="Sandboxed oracle & negative-control validation — runtime results, kept separate from static QC">
        <OperatorToken onChange={setHasToken} />
      </PageHeader>
      <div className="grid gap-4 p-4 md:p-8 lg:grid-cols-3">
        <Panel title="Execution capacity" className="lg:col-span-1">
          <div className="space-y-3 p-4">
            {st ? (
              <>
                <div className="flex items-center justify-between"><span className="text-muted">Workers</span>{st.workers.length ? <Status value="ok" /> : <Status value="error: no exec worker" />}</div>
                {st.workers.map((w) => <div key={w} className="font-mono text-xs text-muted">{w}</div>)}
                <Meter label="Parallel slots" used={st.in_use?.slots ?? 0} max={st.capacity.slots} />
                <Meter label="CPU" used={(st.in_use?.cpu_milli ?? 0) / 1000} max={st.capacity.cpu_milli / 1000} />
                <Meter label="Memory" used={st.in_use?.mem_mb ?? 0} max={st.capacity.mem_mb} unit=" MB" />
                <dl className="grid grid-cols-2 gap-y-1 text-xs">
                  <dt className="text-muted">Runtime image</dt><dd className="truncate font-mono" title={st.runtime_image}>{st.runtime_image}</dd>
                  <dt className="text-muted">Trusted packages</dt><dd className="font-mono">{st.trusted_packages}</dd>
                  <dt className="text-muted">Uploaded-code execution</dt><dd className="font-mono text-emerald-300">{st.untrusted_execution}</dd>
                  <dt className="text-muted">Control endpoints</dt><dd className="font-mono">{st.control_configured ? "token required" : "disabled"}</dd>
                </dl>
              </>
            ) : <Empty>Loading…</Empty>}
          </div>
        </Panel>
        <div className="lg:col-span-2"><StartPanel onStarted={() => runs.reload()} /></div>
        <Panel title="Runtime runs" className="lg:col-span-3">
          {!runs.data ? <Empty>Loading…</Empty> : runs.data.length === 0 ? <Empty>No runtime runs yet. Start one above.</Empty> : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead><tr><Th>Run</Th><Th>Benchmark</Th><Th>Version</Th><Th>Status</Th><Th>Progress</Th><Th>Runtime</Th><Th>Static QC</Th><Th>Created</Th></tr></thead>
                <tbody className="divide-y divide-line">
                  {runs.data.map((r) => (
                    <tr key={r.id} className="hover:bg-line/40">
                      <Td mono><Link className="hover:text-accent" href={`/executions/${r.id}`}>{r.id.slice(0, 8)}</Link></Td>
                      <Td>{r.benchmark_name}</Td><Td mono>{r.version_label}</Td><Td><Status value={r.status} /></Td>
                      <Td mono>{r.progress_done}/{r.progress_total}</Td><Td><VerdictBadge value={r.verdict} /></Td><Td><VerdictBadge value={r.static_verdict} /></Td>
                      <Td>{fmt(r.created_at)}</Td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
    </>
  );
}
