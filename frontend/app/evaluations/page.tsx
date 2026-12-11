"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { ApiError, evalPost, get, type Benchmark, type BenchmarkDetail, type EvalRun, type PromptTpl, type ProvidersResp } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import OperatorToken from "@/components/OperatorToken";
import { MockBadge } from "@/components/eval";
import { Btn, Empty, ErrorBanner, PageHeader, Panel, Status, Td, Th, fmt } from "@/components/ui";

type Row = { key: string; provider: string; model: string; temperature: number; max_tokens: number };

function ConfigWorkspace() {
  const router = useRouter();
  const prov = useApi(() => get<ProvidersResp>("/api/v1/evaluations/providers"));
  const prompts = useApi(() => get<PromptTpl[]>("/api/v1/evaluations/prompts"));
  const cands = useApi(async () => {
    const bms = await get<Benchmark[]>("/api/v1/benchmarks?limit=200");
    const full = await Promise.all(bms.map((b) => get<BenchmarkDetail>(`/api/v1/benchmarks/${b.id}`)));
    return full.flatMap((b) => b.versions.map((v) => ({ ...v, name: b.name })));
  });
  const [ver, setVer] = useState("");
  const [rows, setRows] = useState<Row[]>([]);
  const [pid, setPid] = useState("mock");
  const [model, setModel] = useState("");
  const [trials, setTrials] = useState(2);
  const [promptKey, setPromptKey] = useState("code-solution@1");
  const [temperature, setTemperature] = useState(0);
  const [maxTokens, setMaxTokens] = useState(2048);
  const [judge, setJudge] = useState("");
  const [approve, setApprove] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const providers = useMemo(() => prov.data?.providers ?? [], [prov.data]);
  const cur = providers.find((p) => p.id === pid);
  const list = cands.data ?? [];
  const chosen = list.find((v) => v.id === ver);
  const billableSel = rows.some((r) => providers.find((p) => p.id === r.provider)?.billable) || providers.find((p) => p.id === judge.split("/")[0])?.billable;
  const anyMock = rows.some((r) => r.provider === "mock") || judge.startsWith("mock/");
  const total = rows.length * trials * 4;
  const judgeOptions = useMemo(() => providers.filter((p) => p.available).flatMap((p) => p.suggested_models.map((m) => `${p.id}/${m}`)), [providers]);

  function add(m: string) {
    const name = m.trim();
    if (!name || !cur) return;
    const key = `${pid}/${name}/${temperature}/${maxTokens}`;
    if (rows.some((r) => r.key === key)) return;
    setRows([...rows, { key, provider: pid, model: name, temperature, max_tokens: maxTokens }]);
    setModel("");
  }
  async function start() {
    setBusy(true); setErr(null);
    const [pn, pv] = promptKey.split("@");
    const jd = judge ? { provider: judge.split("/")[0], model: judge.split("/").slice(1).join("/") } : null;
    try {
      const r = await evalPost<EvalRun>("/runs", {
        version_id: ver, approve_billable: approve && !!billableSel,
        config: { models: rows.map((r) => ({ provider: r.provider, model: r.model, params: { temperature: r.temperature, max_tokens: r.max_tokens } })),
          trials, prompt: { name: pn, version: Number(pv) }, judge: jd },
      });
      router.push(`/evaluations/${r.id}`);
    } catch (e) {
      setErr(e instanceof ApiError && e.status === 401 ? "Operator token missing or wrong." : (e as Error).message);
    } finally { setBusy(false); }
  }
  const field = "rounded border border-line bg-bg px-2 py-1.5 text-fg";
  return (
    <Panel title="Evaluation configuration">
      <div className="space-y-4 p-4">
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1 text-xs text-muted">Benchmark version
            <select aria-label="Benchmark version" value={ver} onChange={(e) => setVer(e.target.value)} className={`${field} w-80 max-w-full`}>
              <option value="">Select a version…</option>
              {list.map((v) => <option key={v.id} value={v.id}>{v.name} @ {v.version}{v.executable ? "" : "  (not executable)"}</option>)}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted">Prompt template
            <select aria-label="Prompt template" value={promptKey} onChange={(e) => setPromptKey(e.target.value)} className={field}>
              {(prompts.data ?? []).map((p) => <option key={p.id} value={`${p.name}@${p.version}`}>{p.name} v{p.version} ({p.response_format})</option>)}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted">Trials per task
            <input aria-label="Trials per task" type="number" min={1} max={20} value={trials} onChange={(e) => setTrials(Math.max(1, Math.min(20, Number(e.target.value) || 1)))} className={`${field} w-20 font-mono`} />
          </label>
        </div>
        {chosen && !chosen.executable && <p role="note" className="text-xs text-amber-300">{chosen.execution_block_reason} Generated code only runs for allow-listed benchmarks.</p>}

        <fieldset className="space-y-2 rounded border border-line p-3">
          <legend className="px-1 text-xs text-muted">Add a model</legend>
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1 text-xs text-muted">Provider
              <select aria-label="Provider" value={pid} onChange={(e) => { setPid(e.target.value); setModel(""); }} className={field}>
                {providers.map((p) => <option key={p.id} value={p.id} disabled={!p.available}>{p.label}{p.available ? "" : " — unavailable"}</option>)}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted">Model
              <input aria-label="Model name" list="model-list" value={model} onChange={(e) => setModel(e.target.value)} placeholder="model id" className={`${field} w-52 font-mono`} />
              <datalist id="model-list">{(cur?.suggested_models ?? []).map((m) => <option key={m} value={m} />)}</datalist>
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted">Temperature
              <input aria-label="Temperature" type="number" step={0.1} min={0} max={2} value={temperature} onChange={(e) => setTemperature(Number(e.target.value))} className={`${field} w-20 font-mono`} />
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted">Max tokens
              <input aria-label="Max tokens" type="number" min={16} max={8192} value={maxTokens} onChange={(e) => setMaxTokens(Number(e.target.value))} className={`${field} w-24 font-mono`} />
            </label>
            <Btn onClick={() => add(model)} disabled={!model.trim() || !cur?.available}>Add model</Btn>
          </div>
          {cur && !cur.available && <p className="text-xs text-amber-300" role="note">{cur.blocked_reason}</p>}
          {cur?.simulated && (
            <div className="flex flex-wrap gap-1.5" aria-label="Mock models">
              {cur.suggested_models.map((m) => <button key={m} onClick={() => add(m)} title={cur.model_notes?.[m]} className="rounded border border-line px-2 py-0.5 font-mono text-[11px] hover:bg-line/60">+ {m}</button>)}
            </div>
          )}
        </fieldset>

        <div>
          <div className="mb-1 text-xs text-muted">Selected models ({rows.length})</div>
          {rows.length === 0 ? <p className="text-xs text-muted">None yet — add at least one. Every model is evaluated on every task, in parallel.</p> : (
            <ul className="flex flex-wrap gap-2">
              {rows.map((r) => (
                <li key={r.key} className="flex items-center gap-2 rounded border border-line px-2 py-1 text-xs">
                  {r.provider === "mock" && <MockBadge />}<span className="font-mono">{r.provider}/{r.model}</span>
                  <span className="text-muted">T={r.temperature} · {r.max_tokens} tok</span>
                  <button aria-label={`Remove ${r.model}`} onClick={() => setRows(rows.filter((x) => x.key !== r.key))} className="text-muted hover:text-red-300">✕</button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <label className="flex flex-col gap-1 text-xs text-muted sm:max-w-md">Optional LLM judge (subjective, advisory — never part of the deterministic score)
          <select aria-label="Judge model" value={judge} onChange={(e) => setJudge(e.target.value)} className={field}>
            <option value="">No judge</option>
            {judgeOptions.map((j) => <option key={j} value={j}>{j}</option>)}
          </select>
        </label>

        {billableSel && (
          <label className="flex items-start gap-2 rounded border border-amber-700/60 bg-amber-950/20 p-3 text-xs text-amber-200">
            <input type="checkbox" checked={approve} onChange={(e) => setApprove(e.target.checked)} className="mt-0.5" />
            <span>I approve billable API calls for this run. A selected provider charges per token; the server also requires <code>LLM_BILLABLE_ENABLED=true</code>.</span>
          </label>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <Btn variant="primary" onClick={start} disabled={!ver || !chosen?.executable || rows.length === 0 || busy || (!!billableSel && !approve)}>{busy ? "Starting…" : "Start evaluation"}</Btn>
          <span className="text-xs text-muted">{rows.length ? `≈ ${total} model calls for a 4-task suite` : ""}{anyMock ? " · includes mock results (simulated)" : ""}</span>
        </div>
        {err && <p role="alert" className="text-xs text-red-300">{err}</p>}
        <p className="text-xs text-muted">Model-written code is never run on the host: it is executed only by the sandboxed exec worker, and only for allow-listed benchmarks.</p>
      </div>
    </Panel>
  );
}

export default function EvaluationsPage() {
  const runs = useApi(() => get<EvalRun[]>("/api/v1/evaluations/runs?limit=100"), (d) => (d?.some((r) => r.status === "queued" || r.status === "running") ? 1500 : 6000));
  const prov = useApi(() => get<ProvidersResp>("/api/v1/evaluations/providers"), 15000);
  const [, setHasToken] = useState(false);
  if (runs.error && !runs.data) return <ErrorBanner error={runs.error} />;
  return (
    <>
      <PageHeader title="Evaluations" sub="Benchmark × model evaluation with deterministic scoring and evidence-based failure analysis">
        <OperatorToken onChange={setHasToken} />
      </PageHeader>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 p-4 md:p-8 lg:grid-cols-3">
        <Panel title="Providers" className="lg:col-span-1">
          <ul className="divide-y divide-line">
            {(prov.data?.providers ?? []).map((p) => (
              <li key={p.id} className="flex items-center justify-between gap-2 px-4 py-2 text-xs">
                <span className="min-w-0 truncate" title={p.blocked_reason ?? p.label}>{p.label}</span>
                <span className="flex shrink-0 items-center gap-2">
                  {p.simulated && <MockBadge />}{p.billable && <span className="rounded border border-line px-1 text-[10px] text-muted">billable</span>}
                  <Status value={p.available ? "ok" : "error: unavailable"} />
                </span>
              </li>
            ))}
            {!prov.data && <Empty>Loading…</Empty>}
          </ul>
          {prov.data && <p className="border-t border-line px-4 py-2 text-[11px] text-muted">{prov.data.note}</p>}
        </Panel>
        <div className="lg:col-span-2"><ConfigWorkspace /></div>
        <Panel title="Evaluation history" className="lg:col-span-3">
          {!runs.data ? <Empty>Loading…</Empty> : runs.data.length === 0 ? <Empty>No evaluations yet. Configure one above.</Empty> : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[40rem]">
                <thead><tr><Th>Run</Th><Th>Benchmark</Th><Th>Models</Th><Th>Status</Th><Th>Progress</Th><Th>Data</Th><Th>Created</Th></tr></thead>
                <tbody className="divide-y divide-line">
                  {runs.data.map((r) => (
                    <tr key={r.id} className="hover:bg-line/40">
                      <Td mono><Link className="hover:text-accent" href={`/evaluations/${r.id}`}>{r.id.slice(0, 8)}</Link></Td>
                      <Td>{r.benchmark_name} <span className="font-mono text-xs text-muted">{r.version_label}</span></Td>
                      <Td mono>{r.config.eval.models.length}×{r.config.eval.trials}</Td>
                      <Td><Status value={r.status} /></Td>
                      <Td>
                        <div className="flex items-center gap-2">
                          <div className="h-1 w-20 rounded bg-line"><div className="h-1 rounded bg-accent" style={{ width: `${r.progress_total ? (r.progress_done / r.progress_total) * 100 : 0}%` }} /></div>
                          <span className="font-mono text-xs">{r.progress_done}/{r.progress_total}</span>
                        </div>
                      </Td>
                      <Td>{r.contains_mock_results ? <MockBadge /> : <span className="text-xs text-muted">real provider</span>}</Td>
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
