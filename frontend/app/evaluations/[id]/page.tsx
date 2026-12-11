"use client";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ApiError, CATEGORY_LABEL, evalPost, evalReportUrl, get, type EvalRun, type EvalSummary, type ModelAgg, type TrialCompare, type TrialDetail, type TrialLight,
} from "@/lib/api";
import { useApi } from "@/lib/useApi";
import OperatorToken from "@/components/OperatorToken";
import { CAT_COLOR, CategoryTag, Legend, MetricBar, MockBadge, MockBanner, ScoreBar, StackedFailures, ms, pct, usd } from "@/components/eval";
import { Btn, Empty, ErrorBanner, PageHeader, Panel, Status, Td, Th } from "@/components/ui";

const ACTIVE = (s?: string) => s === "queued" || s === "running";
const API = "/api/v1/evaluations";

function Comparison({ models }: { models: ModelAgg[] }) {
  const maxP95 = Math.max(1, ...models.map((m) => m.latency_ms.p95 ?? 0));
  const maxTok = Math.max(1, ...models.map((m) => m.tokens.input + m.tokens.output));
  const maxCost = Math.max(1e-9, ...models.map((m) => m.cost_usd.total ?? 0));
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[56rem]" aria-label="Model comparison">
        <thead><tr><Th>Model</Th><Th>Mean score</Th><Th>Pass rate</Th><Th>Rubric (det.)</Th><Th>Failure distribution</Th><Th>Latency p50 / p95</Th><Th>Tokens in / out</Th><Th>Cost</Th></tr></thead>
        <tbody className="divide-y divide-line">
          {models.map((m) => (
            <tr key={m.model_key} className="align-top hover:bg-line/40">
              <Td>
                <div className="flex items-center gap-2"><span className="font-mono text-xs">{m.provider}/{m.model}</span>{m.is_mock && <MockBadge />}</div>
                <div className="mt-0.5 text-[11px] text-muted">{m.n_done}/{m.n_trials} trials{m.inconsistent_tasks.length ? ` · inconsistent on ${m.inconsistent_tasks.length} task(s)` : ""}{m.n_provider_failures ? ` · ${m.n_provider_failures} provider failure(s)` : ""}</div>
              </Td>
              <Td><ScoreBar value={m.mean_score} label={`${m.model} mean score`} />{m.score_stdev ? <div className="mt-0.5 font-mono text-[11px] text-muted">σ {m.score_stdev.toFixed(2)}</div> : null}</Td>
              <Td mono>{pct(m.pass_rate)}</Td>
              <Td mono>{m.mean_rubric_score == null ? "—" : m.mean_rubric_score.toFixed(2)}</Td>
              <Td className="min-w-40"><StackedFailures dist={m.failure_distribution} /></Td>
              <Td><MetricBar value={m.latency_ms.p95} max={maxP95} text={`${ms(m.latency_ms.p50)} / ${ms(m.latency_ms.p95)}`} /></Td>
              <Td>
                <MetricBar value={m.tokens.input + m.tokens.output} max={maxTok} text={`${m.tokens.input} / ${m.tokens.output}`} />
                {m.tokens.trials_missing_usage > 0 && <div className="mt-0.5 text-[11px] text-amber-300">usage missing on {m.tokens.trials_missing_usage} trial(s)</div>}
              </Td>
              <Td>
                <MetricBar value={m.cost_usd.total} max={maxCost} text={m.cost_usd.simulated ? "n/a (simulated)" : usd(m.cost_usd.total)} />
                {!m.cost_usd.simulated && !m.cost_usd.complete && <div className="mt-0.5 text-[11px] text-amber-300">partial: some trials unpriced</div>}
              </Td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function FailureChart({ models }: { models: ModelAgg[] }) {
  const cats = [...new Set(models.flatMap((m) => Object.keys(m.failure_distribution)))].sort();
  return (
    <div>
      <div className="space-y-3 p-4">
        {models.map((m) => {
          const total = Object.values(m.failure_distribution).reduce((a, b) => a + b, 0);
          return (
            <div key={m.model_key}>
              <div className="mb-1 flex justify-between text-xs"><span className="font-mono">{m.model}</span><span className="text-muted">{total} trials</span></div>
              <div className="flex h-4 overflow-hidden rounded bg-line">
                {Object.entries(m.failure_distribution).sort().map(([k, v]) => (
                  <div key={k} title={`${CATEGORY_LABEL[k] ?? k}: ${v}`} className="flex items-center justify-center text-[10px] font-semibold text-black" style={{ width: `${(v / total) * 100}%`, background: CAT_COLOR[k] ?? "#71717a" }}>{v}</div>
                ))}
              </div>
            </div>
          );
        })}
      </div>
      <Legend cats={cats} />
    </div>
  );
}

function TaskMatrix({ models, tasks, onPick }: { models: ModelAgg[]; tasks: string[]; onPick: (task: string, model_key: string) => void }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[32rem]" aria-label="Task by model matrix">
        <thead><tr><Th>Task</Th>{models.map((m) => <Th key={m.model_key}><span className="font-mono">{m.model}</span></Th>)}</tr></thead>
        <tbody className="divide-y divide-line">
          {tasks.map((t) => (
            <tr key={t}>
              <Td mono>{t}</Td>
              {models.map((m) => {
                const c = m.tasks[t];
                return (
                  <Td key={m.model_key}>
                    {!c ? <span className="text-muted">—</span> : (
                      <button onClick={() => onPick(t, m.model_key)} title={`${c.categories.map((x) => CATEGORY_LABEL[x] ?? x).join(", ")} — open in trace explorer`}
                        className="flex items-center gap-2 rounded px-1 hover:bg-line/60">
                        <span className="font-mono text-xs">{c.mean.toFixed(2)}</span>
                        {c.inconsistent && <span title="Scores differ between trials" className="text-[11px] text-amber-300">±{(c.max - c.min).toFixed(2)}</span>}
                        <span className="flex gap-0.5">{c.categories.map((x) => <span key={x} className="h-2 w-2 rounded-sm" style={{ background: CAT_COLOR[x] ?? "#71717a" }} />)}</span>
                      </button>
                    )}
                  </Td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Pre({ children, label }: { children: string; label: string }) {
  return <pre tabIndex={0} aria-label={label} className="max-h-72 overflow-auto whitespace-pre-wrap break-words rounded border border-line bg-bg p-3 font-mono text-xs">{children}</pre>;
}

function TrialView({ t, compact = false }: { t: TrialDetail; compact?: boolean }) {
  const c = t.classification;
  return (
    <div className="space-y-4 p-4" data-testid="trial-detail">
      <div className="flex flex-wrap items-center gap-3">
        <span className="font-mono text-xs">{t.model_key} · {t.task_slug}</span>{t.is_mock && <MockBadge />}<Status value={t.status} />
        <ScoreBar value={t.final_score} label="final score" /><span className="text-[11px] text-muted">deterministic</span>
      </div>
      {c && (
        <section aria-label="Failure classification" className="rounded border border-line p-3">
          <div className="mb-1 flex flex-wrap items-center gap-2"><CategoryTag value={c.category} /><span className="font-mono text-xs text-muted">confidence {pct(c.confidence)}</span></div>
          <p className="text-xs">{c.summary}</p>
          <p className="mt-1 text-[11px] text-muted">Classification describes observable behaviour only; it is not an inference about the model&apos;s internal reasoning.</p>
          {c.evidence.length > 0 && <details className="mt-2"><summary className="cursor-pointer text-xs text-muted">Evidence ({c.evidence.length})</summary><Pre label="classification evidence">{JSON.stringify(c.evidence, null, 2)}</Pre></details>}
        </section>
      )}
      {t.score && (
        <section aria-label="Score breakdown">
          <h3 className="mb-1 text-xs font-medium uppercase tracking-wider text-muted">Assertions (deterministic)</h3>
          <div className="overflow-x-auto"><table className="w-full min-w-[26rem]">
            <thead><tr><Th>Assertion</Th><Th>Weight</Th><Th>Score</Th><Th>Detail</Th></tr></thead>
            <tbody className="divide-y divide-line">{t.score.assertions.map((a) => (
              <tr key={a.id}><Td mono>{a.id}<span className="ml-1 text-muted">{a.passed ? "✓" : "✗"}</span></Td><Td mono>{a.weight}</Td><Td mono>{a.score.toFixed(2)}</Td><Td className="text-xs text-muted">{a.detail}</Td></tr>
            ))}</tbody></table></div>
          {t.score.rubric?.criteria?.length > 0 && (
            <>
              <h3 className="mb-1 mt-3 text-xs font-medium uppercase tracking-wider text-muted">Rubric (coverage {pct(t.score.rubric.coverage)} — manual criteria are not scored)</h3>
              <ul className="space-y-1 text-xs">{t.score.rubric.criteria.map((r) => (
                <li key={r.id} className="flex flex-wrap justify-between gap-2 rounded border border-line px-2 py-1"><span><span className="font-mono">{r.id}</span> <span className="text-muted">· {r.kind} · w{r.weight}</span></span><span className="font-mono">{r.score == null ? "unscored" : r.score.toFixed(2)}</span></li>
              ))}</ul>
            </>
          )}
          {t.score.execution && <p className="mt-2 text-xs">Sandbox execution: <Status value={t.score.execution.outcome} /> {t.score.execution.total != null && <span className="font-mono text-muted">{t.score.execution.passed}/{t.score.execution.total} tests passed</span>}{t.exec_job_id && <span className="font-mono text-muted"> · sandbox job {t.exec_job_id.slice(0, 8)}</span>}</p>}
        </section>
      )}
      {t.judge && (
        <section aria-label="LLM judge" className="rounded border border-dashed border-violet-700/60 bg-violet-950/10 p-3">
          <div className="mb-1 flex items-center gap-2 text-xs"><span className="rounded border border-violet-700/60 px-1.5 py-0.5 font-mono text-[10px] uppercase text-violet-300">subjective</span><Status value={t.judge.status} />{t.judge.score != null && <span className="font-mono">{t.judge.score.toFixed(2)}</span>}</div>
          <p className="text-[11px] text-muted">{t.judge.note ?? "LLM judgment: advisory only, not part of the deterministic score."}</p>
          {t.judge.error && <p className="text-xs text-red-300">{t.judge.error}</p>}
          {t.judge.criteria?.map((j) => <p key={j.id} className="mt-1 text-xs"><span className="font-mono">{j.id}</span> {j.score}{j.rationale ? ` — ${j.rationale}` : ""}</p>)}
        </section>
      )}
      {!compact && (
        <section aria-label="Request">
          <h3 className="mb-1 text-xs font-medium uppercase tracking-wider text-muted">Request · {t.request?.prompt} · {JSON.stringify(t.params)}</h3>
          {t.request?.messages.map((m, i) => <details key={i} className="mb-1"><summary className="cursor-pointer text-xs text-muted">{m.role} message</summary><Pre label={`${m.role} message`}>{m.content}</Pre></details>)}
        </section>
      )}
      <section aria-label="Response">
        <h3 className="mb-1 text-xs font-medium uppercase tracking-wider text-muted">Response text {t.parse && <span className="normal-case">· parse {t.parse.ok ? "ok" : "failed"}{t.parse.lenient ? " (lenient)" : ""}</span>}</h3>
        {t.parse && !t.parse.ok && <p className="mb-1 text-xs text-red-300">{t.parse.errors.join("; ")}</p>}
        {t.response_text != null ? <Pre label="response text">{t.response_text}</Pre> : <p className="text-xs text-muted">No response was received{t.error ? `: ${t.error}` : ""}.</p>}
      </section>
      <dl className="grid grid-cols-2 gap-y-1 text-xs sm:grid-cols-4">
        <dt className="text-muted">Latency</dt><dd className="font-mono">{ms(t.latency_ms)}</dd>
        <dt className="text-muted">Tokens in/out</dt><dd className="font-mono">{t.usage ? `${t.usage.input_tokens} / ${t.usage.output_tokens}` : "not reported"}</dd>
        <dt className="text-muted">Cost</dt><dd className="font-mono">{t.is_mock ? "n/a (simulated)" : usd(t.cost_usd)}</dd>
        <dt className="text-muted">Attempts</dt><dd className="font-mono">{t.attempts}</dd>
      </dl>
      <p className="text-[11px] text-muted">{t.observability_note}</p>
    </div>
  );
}

function Explorer({ runId, summary, preset, onPresetUsed }: { runId: string; summary: EvalSummary | null; preset: { task?: string; model_key?: string } | null; onPresetUsed: () => void }) {
  const [f, setF] = useState({ model_key: "", task: "", category: "", status: "", q: "" });
  useEffect(() => {
    if (preset) { setF((p) => ({ ...p, task: preset.task ?? "", model_key: preset.model_key ?? "" })); onPresetUsed(); }
  }, [preset, onPresetUsed]);
  const [sel, setSel] = useState<string | null>(null);
  const [cmp, setCmp] = useState<string[]>([]);
  const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
  const trials = useApi(() => get<{ total: number; items: TrialLight[] }>(`${API}/runs/${runId}/trials?${qs}`), summary && ACTIVE(summary.run_status) ? 2500 : 0, [qs, summary?.run_status]);
  const detail = useApi(() => (sel ? get<TrialDetail>(`${API}/trials/${sel}`) : Promise.resolve(null)), 0, [sel]);
  const compare = useApi(() => (cmp.length === 2 ? get<TrialCompare>(`${API}/trials/${cmp[0]}/compare/${cmp[1]}`) : Promise.resolve(null)), 0, [cmp.join(",")]);
  const items = trials.data?.items ?? [];
  const cats = [...new Set(summary?.models.flatMap((m) => Object.keys(m.failure_distribution)) ?? [])].sort();
  const sel2 = "rounded border border-line bg-bg px-2 py-1 text-xs text-fg";
  const toggle = (id: string) => setCmp((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c.slice(-1), id]));
  return (
    <Panel title="Trace explorer" className="lg:col-span-3" action={<span className="text-xs text-muted">{trials.data ? `${trials.data.total} trials` : ""}</span>}>
      <div className="flex flex-wrap items-end gap-2 border-b border-line p-3">
        <select aria-label="Filter model" className={sel2} value={f.model_key} onChange={(e) => setF({ ...f, model_key: e.target.value })}>
          <option value="">All models</option>{summary?.models.map((m) => <option key={m.model_key} value={m.model_key}>{m.model_key}</option>)}</select>
        <select aria-label="Filter task" className={sel2} value={f.task} onChange={(e) => setF({ ...f, task: e.target.value })}>
          <option value="">All tasks</option>{summary?.tasks.map((t) => <option key={t} value={t}>{t}</option>)}</select>
        <select aria-label="Filter category" className={sel2} value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>
          <option value="">All outcomes</option>{cats.map((c) => <option key={c} value={c}>{CATEGORY_LABEL[c] ?? c}</option>)}</select>
        <select aria-label="Filter status" className={sel2} value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
          <option value="">Any status</option>{["queued", "calling", "executing", "completed", "failed", "cancelled"].map((s) => <option key={s}>{s}</option>)}</select>
        <input aria-label="Search responses" className={`${sel2} w-48`} placeholder="Search response text…" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <button className="text-xs text-muted hover:text-fg" onClick={() => setF({ model_key: "", task: "", category: "", status: "", q: "" })}>Clear</button>
      </div>
      <div className="grid lg:grid-cols-5">
        <div className="max-h-[34rem] overflow-auto border-b border-line lg:col-span-2 lg:border-b-0 lg:border-r">
          {items.length === 0 ? <Empty>No trials match.</Empty> : (
            <table className="w-full" aria-label="Trials">
              <thead className="sticky top-0 bg-panel"><tr><Th>Cmp</Th><Th>Trial</Th><Th>Score</Th><Th>Outcome</Th></tr></thead>
              <tbody className="divide-y divide-line">
                {items.map((t) => (
                  <tr key={t.id} className={`cursor-pointer hover:bg-line/40 ${sel === t.id ? "bg-line/60" : ""}`}>
                    <Td><input type="checkbox" aria-label={`Compare ${t.model} ${t.task_slug} #${t.trial_index}`} checked={cmp.includes(t.id)} onChange={() => toggle(t.id)} /></Td>
                    <Td><button className="text-left" onClick={() => { setSel(t.id); setCmp((c) => c); }} aria-label={`Open ${t.model} ${t.task_slug} #${t.trial_index}`}>
                      <div className="font-mono text-xs">{t.model}{t.is_mock && <span className="ml-1"><MockBadge /></span>}</div><div className="text-[11px] text-muted">{t.task_slug} · #{t.trial_index}</div></button></Td>
                    <Td mono>{t.final_score == null ? "—" : t.final_score.toFixed(2)}</Td>
                    <Td><CategoryTag value={t.category} /></Td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        <div className="max-h-[34rem] overflow-auto lg:col-span-3">
          {sel && detail.data ? <TrialView t={detail.data} /> : <Empty>Select a trial to inspect its request, response, scoring decisions and failure evidence. Tick two to compare.</Empty>}
        </div>
      </div>
      {cmp.length === 2 && compare.data && (
        <div className="border-t border-line" data-testid="compare">
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2">
            <h3 className="text-xs font-medium uppercase tracking-wider text-muted">Side-by-side comparison</h3>
            <span className="font-mono text-xs">score Δ {compare.data.score_delta == null ? "—" : compare.data.score_delta.toFixed(2)}{compare.data.same_task ? "" : " · different tasks"}</span>
          </div>
          <div className="grid lg:grid-cols-2 lg:divide-x lg:divide-line"><TrialView t={compare.data.a} compact /><TrialView t={compare.data.b} compact /></div>
          {compare.data.response_diff.length > 0 && <div className="p-4"><h4 className="mb-1 text-xs text-muted">Response diff (a → b)</h4><Pre label="response diff">{compare.data.response_diff.join("\n")}</Pre></div>}
        </div>
      )}
    </Panel>
  );
}

export default function EvaluationDetail() {
  const { id } = useParams<{ id: string }>();
  const run = useApi(() => get<EvalRun>(`${API}/runs/${id}`), (d) => (ACTIVE(d?.status) ? 1500 : 0), [id]);
  const summary = useApi(() => get<EvalSummary>(`${API}/runs/${id}/summary`), (d) => (ACTIVE(d?.run_status) ? 2000 : 0), [id, run.data?.status]);
  const [preset, setPreset] = useState<{ task?: string; model_key?: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const r = run.data;
  const s = summary.data;
  const clearPreset = useCallback(() => setPreset(null), []);
  const failure = useMemo(() => s?.models ?? [], [s]);
  if (run.error && !r) return <ErrorBanner error={run.error} />;
  if (!r) return <Empty>Loading…</Empty>;
  async function act(path: string) {
    setErr(null);
    try { await evalPost(`/runs/${id}${path}`); run.reload(); summary.reload(); }
    catch (e) { setErr(e instanceof ApiError && e.status === 401 ? "Operator token missing or wrong." : (e as Error).message); }
  }
  const cfg = r.config.eval;
  return (
    <>
      <PageHeader title={<span className="flex items-center gap-2">Evaluation <span className="font-mono text-sm text-muted">{r.id.slice(0, 8)}</span>{r.contains_mock_results && <MockBadge />}</span>}
        sub={<>{r.benchmark_name} <span className="font-mono">{r.version_label}</span> · prompt {r.config.prompt.name} v{r.config.prompt.version} · {cfg.models.length} model(s) × {cfg.trials} trial(s)</>}>
        <div className="flex flex-wrap items-center gap-2">
          <OperatorToken />
          {ACTIVE(r.status) && <Btn onClick={() => act("/cancel")}>Cancel</Btn>}
          <Btn href={evalReportUrl(r.id)} title="Download the JSON evaluation report (credentials redacted)">Download report</Btn>
        </div>
      </PageHeader>
      {r.contains_mock_results && <MockBanner />}
      {err && <p role="alert" className="mx-4 mt-3 text-xs text-red-300 md:mx-8">{err}</p>}
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 p-4 md:p-8 lg:grid-cols-3">
        <Panel title="Live progress" className="lg:col-span-3">
          <div className="space-y-2 p-4">
            <div className="flex flex-wrap items-center gap-3"><Status value={r.status} /><span className="font-mono text-xs">{r.progress_done}/{r.progress_total} trials</span>
              {Object.entries(r.trial_counts).map(([k, v]) => <span key={k} className="font-mono text-[11px] text-muted">{k}: {v}</span>)}</div>
            <div className="h-1.5 rounded bg-line" role="progressbar" aria-valuenow={r.progress_done} aria-valuemax={r.progress_total} aria-label="Evaluation progress">
              <div className="h-1.5 rounded bg-accent transition-all" style={{ width: `${r.progress_total ? (r.progress_done / r.progress_total) * 100 : 0}%` }} /></div>
            {r.error && <p className="text-xs text-red-300">{r.error}</p>}
            {r.config.skipped_tasks && Object.keys(r.config.skipped_tasks).length > 0 && <p className="text-xs text-amber-300">Skipped tasks: {Object.entries(r.config.skipped_tasks).map(([k, v]) => `${k} (${v})`).join("; ")}</p>}
            {cfg.judge && <p className="text-xs text-muted">LLM judge: <span className="font-mono">{cfg.judge.provider}/{cfg.judge.model}</span> — subjective and advisory, shown separately from deterministic scores.</p>}
          </div>
        </Panel>
        <Panel title="Multi-model comparison" className="lg:col-span-3">
          {!s || s.models.length === 0 ? <Empty>Waiting for results…</Empty> : <Comparison models={s.models} />}
        </Panel>
        <Panel title="Failure distribution" className="lg:col-span-1">{failure.length ? <FailureChart models={failure} /> : <Empty>No data yet.</Empty>}</Panel>
        <Panel title="Task × model (mean score; click to inspect)" className="lg:col-span-2">
          {s && s.models.length ? <TaskMatrix models={s.models} tasks={s.tasks} onPick={(task, model_key) => setPreset({ task, model_key })} /> : <Empty>No data yet.</Empty>}
        </Panel>
        <Explorer runId={id} summary={s} preset={preset} onPresetUsed={clearPreset} />
      </div>
    </>
  );
}
