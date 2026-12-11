"use client";
import { useMemo, useState } from "react";
import { ApiError, api, get, opPost, type Baseline, type EvalRun, type PairCmp, type RegressionListItem, type RegressionResult, type TaskRow } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import OperatorToken from "@/components/OperatorToken";
import IntelNav from "@/components/IntelNav";
import { Heatmap } from "@/components/charts";
import { MockBadge, MockBanner } from "@/components/eval";
import { Btn, Empty, ErrorBanner, PageHeader, Panel, Td, Th, fmt } from "@/components/ui";

const VERDICT: Record<string, { cls: string; label: string }> = {
  regression: { cls: "border-red-700/60 bg-red-950/40 text-red-300", label: "REGRESSION" },
  no_regression: { cls: "border-emerald-700/60 bg-emerald-950/40 text-emerald-300", label: "NO REGRESSION" },
  inconclusive: { cls: "border-violet-700/60 bg-violet-950/40 text-violet-300", label: "INCONCLUSIVE" },
  incomparable: { cls: "border-violet-700/60 bg-violet-950/40 text-violet-300", label: "INCOMPARABLE" },
};
const STATUS_TONE: Record<string, string> = { regression: "text-red-300", improvement: "text-emerald-300", stable: "text-muted", insufficient_samples: "text-violet-300", incomparable: "text-violet-300", missing_in_base: "text-violet-300", missing_in_candidate: "text-violet-300" };
const METRIC_LABEL: Record<string, string> = { mean_score: "Mean score", pass_rate: "Pass rate", latency_p50_ms: "Latency p50 (ms)", latency_p95_ms: "Latency p95 (ms)", tokens_per_trial: "Tokens / trial", cost_per_trial_usd: "Cost / trial (USD)" };
const THRESHOLD_FIELDS: { key: string; label: string; step: number }[] = [
  { key: "score_drop", label: "Score drop", step: 0.01 }, { key: "pass_rate_drop", label: "Pass-rate drop", step: 0.01 }, { key: "latency_increase_pct", label: "Latency +%", step: 5 },
  { key: "token_increase_pct", label: "Tokens +%", step: 5 }, { key: "min_samples", label: "Min samples", step: 1 }, { key: "consistency_range", label: "Inconsistency range", step: 0.05 },
];

function Verdict({ r }: { r: RegressionResult }) {
  const v = VERDICT[r.verdict];
  return (
    <div className="flex flex-wrap items-center gap-3 p-4">
      <span className={`rounded border px-3 py-1 font-mono text-xl font-semibold ${v.cls}`} data-testid="regression-verdict">{v.label}</span>
      <div className="min-w-0 text-sm">
        {r.reason && <p>{r.reason}</p>}
        <p className="text-xs text-muted">{r.summary.regressions} regressed · {r.summary.improvements} improved · {r.summary.compared_tasks} task comparison(s) · {r.summary.metric_breaches ?? 0} metric breach(es) · {r.summary.insufficient_samples ?? 0} with insufficient samples</p>
      </div>
    </div>
  );
}

function PairView({ pair, id, sel: selAll, setSel: setAll }: { pair: PairCmp; id: string; sel: string | null; setSel: (s: string | null) => void }) {
  const sel = selAll?.startsWith(`${id}|`) ? selAll.slice(id.length + 1) : null;  // selection is scoped to this model pair
  const setSel = (t: string | null) => setAll(t == null ? null : `${id}|${t}`);
  const tasks = pair.tasks.map((t) => t.task);
  const byTask = useMemo(() => Object.fromEntries(pair.tasks.map((t) => [t.task, t])), [pair]);
  const row: TaskRow | null = sel ? byTask[sel] ?? null : null;
  if (!pair.comparable) return <p className="p-4 text-sm text-violet-300" role="note">Not comparable: {pair.reason}</p>;
  return (
    <div>
      <div className="overflow-x-auto"><table className="w-full min-w-[40rem]" aria-label={`Metrics for ${pair.model}`}>
        <thead><tr><Th>Metric</Th><Th>Baseline</Th><Th>Candidate</Th><Th>Change</Th><Th>Threshold</Th><Th>Result</Th></tr></thead>
        <tbody className="divide-y divide-line">
          {pair.metrics.map((m) => (
            <tr key={m.metric}>
              <Td>{METRIC_LABEL[m.metric] ?? m.metric}</Td><Td mono>{m.base ?? "—"}</Td><Td mono>{m.candidate ?? "—"}</Td>
              <Td mono>{m.pct_change != null && m.metric !== "mean_score" && m.metric !== "pass_rate" ? `${m.pct_change > 0 ? "+" : ""}${m.pct_change}%` : m.delta != null ? `${m.delta > 0 ? "+" : ""}${m.delta}` : "—"}</Td>
              <Td mono>{m.threshold ?? "—"}</Td>
              <Td className="text-xs">{m.status === "unavailable" ? <span className="text-violet-300">unavailable — {m.reason}</span> : m.breach ? <span className="text-red-300">breach</span> : <span className="text-muted">ok</span>}{m.note && <div className="text-amber-300">{m.note}</div>}</Td>
            </tr>
          ))}
        </tbody></table></div>
      <h3 className="px-4 pt-4 text-xs font-medium uppercase tracking-wider text-muted">Task-level changes</h3>
      <div className="grid lg:grid-cols-2">
        <Heatmap caption={`Task regression heatmap for ${pair.model}`} rows={tasks} cols={[{ key: "d", label: "Δ score" }]} selected={sel ? `${sel}|d` : null} onPick={(r) => setSel(r)}
          cell={(r) => { const t = byTask[r]; const ok = t.delta != null; return { delta: t.delta, hatched: !ok, text: ok ? `${(t.delta as number) > 0 ? "+" : ""}${(t.delta as number).toFixed(2)}` : "n/a", title: `${r}: ${t.status}${t.reason ? ` — ${t.reason}` : ""}` }; }} />
        <div className="border-t border-line p-4 lg:border-l lg:border-t-0" aria-live="polite">
          {!row ? <p className="text-sm text-muted">Select a task to see the evidence behind its status.</p> : (
            <div className="space-y-2 text-xs" data-testid="task-evidence">
              <div className="flex items-center gap-2"><span className="font-mono text-sm">{row.task}</span><span className={`font-mono ${STATUS_TONE[row.status]}`}>{row.status}</span>{row.confidence && <span className="text-muted">confidence {row.confidence}</span>}</div>
              {row.reason && <p className="text-violet-300">{row.reason}</p>}
              <table className="w-full"><thead><tr><Th>&nbsp;</Th><Th>Baseline</Th><Th>Candidate</Th></tr></thead><tbody className="divide-y divide-line">
                {(["mean", "min", "max", "stdev", "n_scored", "n_excluded", "n_missing"] as const).map((k) => (
                  <tr key={k}><Td>{k.replace("_", " ")}</Td><Td mono>{row.base?.[k] ?? "—"}</Td><Td mono>{row.candidate?.[k] ?? "—"}</Td></tr>))}
              </tbody></table>
              {[["Baseline", row.base], ["Candidate", row.candidate]].map(([l, s]) => s && Object.keys((s as NonNullable<TaskRow["base"]>).excluded_by_category).length > 0 && (
                <p key={l as string} className="text-muted">{l as string} excluded (not scored, not zero): {Object.entries((s as NonNullable<TaskRow["base"]>).excluded_by_category).map(([k, v]) => `${k} ×${v}`).join(", ")}</p>))}
              {row.inconsistent && <p className="text-amber-300">Trials disagree with each other (range above the consistency limit): treat this delta with caution.</p>}
              {row.within_noise && <p className="text-amber-300">The change is smaller than the observed trial-to-trial spread.</p>}
            </div>
          )}
        </div>
      </div>
      <div className="overflow-x-auto border-t border-line"><table className="w-full min-w-[34rem]" aria-label={`Tasks for ${pair.model}`}>
        <thead><tr><Th>Task</Th><Th>Status</Th><Th>Baseline</Th><Th>Candidate</Th><Th>Δ</Th><Th>n</Th></tr></thead>
        <tbody className="divide-y divide-line">
          {pair.tasks.map((t) => (
            <tr key={t.task} className="cursor-pointer hover:bg-line/40" onClick={() => setSel(t.task)}>
              <Td mono>{t.task}</Td><Td><span className={`font-mono text-xs ${STATUS_TONE[t.status]}`}>{t.status}</span></Td>
              <Td mono>{t.base?.mean ?? "—"}</Td><Td mono>{t.candidate?.mean ?? "—"}</Td><Td mono>{t.delta ?? "—"}</Td><Td mono>{t.base?.n_scored ?? 0}/{t.candidate?.n_scored ?? 0}</Td>
            </tr>
          ))}
        </tbody></table></div>
    </div>
  );
}

export default function RegressionPage() {
  const runs = useApi(() => get<EvalRun[]>("/api/v1/evaluations/runs?limit=200"), 8000);
  const baselines = useApi(() => get<Baseline[]>("/api/v1/regression/baselines"), 0);
  const history = useApi(() => get<RegressionListItem[]>("/api/v1/regression/reports?limit=30"), 0);
  const done = (runs.data ?? []).filter((r) => r.status === "completed");
  const [src, setSrc] = useState<"baseline" | "run">("baseline");
  const [baseId, setBaseId] = useState("");
  const [baseRun, setBaseRun] = useState("");
  const [cand, setCand] = useState("");
  const [th, setTh] = useState<Record<string, string>>({});
  const [res, setRes] = useState<RegressionResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sel, setSel] = useState<string | null>(null);
  const [pairs, setPairs] = useState<{ base: string; candidate: string }[]>([]);
  const [bn, setBn] = useState(""); const [bRun, setBRun] = useState(""); const [bMsg, setBMsg] = useState<string | null>(null);
  const label = (r: EvalRun) => `${r.id.slice(0, 8)} · ${r.benchmark_name} ${r.version_label} · ${r.config.eval.models.length}×${r.config.eval.trials}${r.contains_mock_results ? " · MOCK" : ""} · ${fmt(r.created_at)}`;

  const keysOf = (r?: EvalRun) => (r?.config.eval.models ?? []).map((m, i) => ({ key: `${m.provider}/${m.model}#${i}`, label: `${m.provider}/${m.model} (T=${m.params.temperature})` }));
  const baseKeys = src === "baseline" ? (baselines.data ?? []).find((b) => b.id === baseId)?.models.map((m) => ({ key: m.key, label: `${m.provider}/${m.model}` })) ?? [] : keysOf(done.find((r) => r.id === baseRun));
  const candKeys = keysOf(done.find((r) => r.id === cand));

  async function compare() {
    setBusy(true); setErr(null); setSel(null);
    const thresholds = Object.fromEntries(Object.entries(th).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)]));
    try {
      const r = await opPost<RegressionResult>("/regression/compare", { candidate_run_id: cand, ...(src === "baseline" ? { baseline_id: baseId } : { base_run_id: baseRun }), thresholds, ...(pairs.length ? { pairs } : {}) });
      setRes(r); history.reload();
    } catch (e) { setErr(e instanceof ApiError && e.status === 401 ? "Operator token missing or wrong." : (e as Error).message); }
    finally { setBusy(false); }
  }
  async function makeBaseline() {
    setBMsg(null);
    try { const b = await opPost<Baseline>("/regression/baselines", { run_id: bRun, name: bn }); setBMsg(`Baseline “${b.name}” created (immutable snapshot of ${b.scored_trials} scored trials).`); setBn(""); baselines.reload(); }
    catch (e) { setBMsg(e instanceof ApiError && e.status === 401 ? "Operator token missing or wrong." : (e as Error).message); }
  }
  async function setDefault(id: string) { try { await opPost(`/regression/baselines/${id}/default`); baselines.reload(); } catch (e) { setBMsg((e as Error).message); } }
  async function open(id: string) { try { setRes(await get<RegressionResult>(`/api/v1/regression/reports/${id}`)); setSel(null); } catch (e) { setErr((e as Error).message); } }

  if (runs.error && !runs.data) return <ErrorBanner error={runs.error} />;
  const field = "rounded border border-line bg-bg px-2 py-1.5 text-fg";
  const ready = !!cand && (src === "baseline" ? !!baseId : !!baseRun);
  return (
    <>
      <PageHeader title="Regression intelligence" sub="Baseline-versus-candidate evaluation comparison with explicit handling of missing and incomparable data"><OperatorToken /></PageHeader>
      <IntelNav />
      {res?.contains_mock && <MockBanner />}
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 p-4 md:p-8 lg:grid-cols-3">
        <Panel title="Compare" className="lg:col-span-2">
          <div className="space-y-3 p-4">
            <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Baseline source">
              {(["baseline", "run"] as const).map((s) => (
                <button key={s} role="radio" aria-checked={src === s} onClick={() => setSrc(s)} className={`rounded border px-3 py-1 text-xs ${src === s ? "border-accent text-fg" : "border-line text-muted hover:text-fg"}`}>
                  {s === "baseline" ? "Immutable baseline" : "Another run (live data)"}</button>))}
            </div>
            <div className="flex flex-wrap items-end gap-3">
              {src === "baseline" ? (
                <label className="flex flex-col gap-1 text-xs text-muted">Baseline
                  <select aria-label="Baseline" className={`${field} w-72 max-w-full`} value={baseId} onChange={(e) => setBaseId(e.target.value)}>
                    <option value="">Select a baseline…</option>
                    {(baselines.data ?? []).map((b) => <option key={b.id} value={b.id}>{b.name}{b.is_default ? " (default)" : ""} · {b.version ?? "?"}{b.contains_mock ? " · MOCK" : ""}</option>)}
                  </select></label>
              ) : (
                <label className="flex flex-col gap-1 text-xs text-muted">Baseline run
                  <select aria-label="Baseline run" className={`${field} w-72 max-w-full`} value={baseRun} onChange={(e) => setBaseRun(e.target.value)}>
                    <option value="">Select a run…</option>{done.map((r) => <option key={r.id} value={r.id}>{label(r)}</option>)}
                  </select></label>
              )}
              <label className="flex flex-col gap-1 text-xs text-muted">Candidate run
                <select aria-label="Candidate run" className={`${field} w-72 max-w-full`} value={cand} onChange={(e) => setCand(e.target.value)}>
                  <option value="">Select a run…</option>{done.map((r) => <option key={r.id} value={r.id}>{label(r)}</option>)}
                </select></label>
            </div>
            <details className="text-xs"><summary className="cursor-pointer text-muted">Model pairing ({pairs.length ? `${pairs.length} custom pair(s)` : "automatic: identical model + parameters"})</summary>
              <div className="mt-2 space-y-2">
                {pairs.map((pr, i) => (
                  <div key={i} className="flex flex-wrap items-center gap-2">
                    <select aria-label={`Pair ${i + 1} baseline model`} className={`${field} text-xs`} value={pr.base} onChange={(e) => setPairs(pairs.map((x, j) => (j === i ? { ...x, base: e.target.value } : x)))}>{baseKeys.map((k) => <option key={k.key} value={k.key}>{k.label}</option>)}</select>
                    <span className="text-muted">→</span>
                    <select aria-label={`Pair ${i + 1} candidate model`} className={`${field} text-xs`} value={pr.candidate} onChange={(e) => setPairs(pairs.map((x, j) => (j === i ? { ...x, candidate: e.target.value } : x)))}>{candKeys.map((k) => <option key={k.key} value={k.key}>{k.label}</option>)}</select>
                    <button aria-label={`Remove pair ${i + 1}`} className="text-muted hover:text-red-300" onClick={() => setPairs(pairs.filter((_, j) => j !== i))}>✕</button>
                  </div>))}
                <Btn onClick={() => setPairs([...pairs, { base: baseKeys[0]?.key ?? "", candidate: candKeys[0]?.key ?? "" }])} disabled={!baseKeys.length || !candKeys.length}>Add model pair</Btn>
                <p className="text-muted">Pair different models or configurations to compare them head-to-head. Mock and real models cannot be paired.</p>
              </div></details>
            <details className="text-xs"><summary className="cursor-pointer text-muted">Regression thresholds (leave blank for defaults)</summary>
              <div className="mt-2 flex flex-wrap gap-3">
                {THRESHOLD_FIELDS.map((f) => (
                  <label key={f.key} className="flex flex-col gap-1 text-muted">{f.label}
                    <input aria-label={f.label} type="number" min={0} step={f.step} value={th[f.key] ?? ""} onChange={(e) => setTh({ ...th, [f.key]: e.target.value })} className={`${field} w-24 font-mono`} /></label>))}
              </div></details>
            <div className="flex flex-wrap items-center gap-3">
              <Btn variant="primary" onClick={compare} disabled={!ready || busy}>{busy ? "Comparing…" : "Compare"}</Btn>
              <span className="text-xs text-muted">Only scored trials count. Provider/infrastructure errors, inconclusive trials and unfinished trials are excluded and reported — never treated as zero or as a pass.</span>
            </div>
            {err && <p role="alert" className="text-xs text-red-300">{err}</p>}
          </div>
        </Panel>
        <Panel title="Baselines">
          <div className="space-y-3 p-4">
            {(baselines.data ?? []).length === 0 ? <p className="text-xs text-muted">No baselines yet.</p> : (
              <ul className="space-y-2">{(baselines.data ?? []).map((b) => (
                <li key={b.id} className="rounded border border-line p-2 text-xs">
                  <div className="flex flex-wrap items-center gap-2"><span className="font-mono">{b.name}</span>{b.is_default && <span className="rounded border border-emerald-700/60 px-1 text-[10px] text-emerald-300">default</span>}{b.contains_mock && <MockBadge />}</div>
                  <div className="text-muted">{b.version} · {b.scored_trials}/{b.trials} scored trials · snapshot {b.content_hash.slice(0, 8)} · immutable</div>
                  {!b.is_default && <button className="mt-1 text-accent hover:underline" onClick={() => setDefault(b.id)}>Make default</button>}
                </li>))}</ul>)}
            <div className="space-y-2 border-t border-line pt-3">
              <div className="text-xs text-muted">Freeze a completed run as a baseline</div>
              <select aria-label="Run to freeze" className={`${field} w-full text-xs`} value={bRun} onChange={(e) => setBRun(e.target.value)}><option value="">Select a run…</option>{done.map((r) => <option key={r.id} value={r.id}>{label(r)}</option>)}</select>
              <div className="flex gap-2"><input aria-label="Baseline name" placeholder="name" value={bn} onChange={(e) => setBn(e.target.value)} className={`${field} min-w-0 flex-1 text-xs`} /><Btn onClick={makeBaseline} disabled={!bRun || !bn.trim()}>Create</Btn></div>
              {bMsg && <p role="status" className="text-xs text-muted">{bMsg}</p>}
            </div>
          </div>
        </Panel>

        {res && (
          <>
            <Panel title="Result" className="lg:col-span-3" action={res.id ? (
              <span className="flex gap-3 text-xs">{(["json", "html", "csv"] as const).map((f) => <a key={f} className="text-accent hover:underline" href={api(`/regression/reports/${res.id}/report?format=${f}`)}>{f.toUpperCase()}</a>)}</span>) : null}>
              <Verdict r={res} />
              <div className="grid gap-px border-t border-line bg-line text-xs sm:grid-cols-2">
                <div className="bg-panel p-3"><div className="text-muted">Baseline</div><div className="font-mono">{res.base.run_id?.slice(0, 8)} · {res.base.version} · {res.base.prompt ? `${res.base.prompt.name} v${res.base.prompt.version}` : "—"} · {res.base.trials_per_task} trials/task</div></div>
                <div className="bg-panel p-3"><div className="text-muted">Candidate</div><div className="font-mono">{res.candidate.run_id?.slice(0, 8)} · {res.candidate.version} · {res.candidate.prompt ? `${res.candidate.prompt.name} v${res.candidate.prompt.version}` : "—"} · {res.candidate.trials_per_task} trials/task</div></div>
              </div>
              {(res.compatibility.blocking.length > 0 || res.notes.length > 0 || res.unmatched_base.length > 0 || res.unmatched_candidate.length > 0) && (
                <ul className="space-y-1 border-t border-line p-4 text-xs" aria-label="Compatibility notes">
                  {res.compatibility.blocking.map((b) => <li key={b} className="text-red-300">✗ {b}</li>)}
                  {res.notes.map((n) => <li key={n} className="text-amber-300">• {n}</li>)}
                  {res.unmatched_base.length > 0 && <li className="text-violet-300">Baseline-only model configurations (not compared): {res.unmatched_base.join(", ")}</li>}
                  {res.unmatched_candidate.length > 0 && <li className="text-violet-300">Candidate-only model configurations (not compared): {res.unmatched_candidate.join(", ")}</li>}
                </ul>)}
            </Panel>
            {res.pairs.map((p) => (
              <Panel key={`${p.base_model}|${p.candidate_model}`} className="lg:col-span-3" title={`${p.provider}/${p.model} — ${p.matched_by}`} action={p.is_mock ? <MockBadge /> : undefined}>
                <PairView pair={p} id={`${p.base_model}>${p.candidate_model}`} sel={sel} setSel={setSel} />
              </Panel>))}
          </>
        )}
        <Panel title="Stored comparisons" className="lg:col-span-3">
          {!history.data ? <Empty>Loading…</Empty> : history.data.length === 0 ? <Empty>No comparisons yet.</Empty> : (
            <div className="overflow-x-auto"><table className="w-full min-w-[34rem]"><thead><tr><Th>When</Th><Th>Verdict</Th><Th>Regressed</Th><Th>Improved</Th><Th>Data</Th><Th /></tr></thead><tbody className="divide-y divide-line">
              {history.data.map((h) => (<tr key={h.id} className="hover:bg-line/40"><Td>{fmt(h.created_at)}</Td><Td mono>{h.verdict}</Td><Td mono>{h.regressions}</Td><Td mono>{h.improvements}</Td><Td>{h.contains_mock ? <MockBadge /> : <span className="text-xs text-muted">real</span>}</Td>
                <Td><button className="text-xs text-accent hover:underline" onClick={() => open(h.id)}>Open</button></Td></tr>))}</tbody></table></div>)}
        </Panel>
      </div>
    </>
  );
}
