"use client";
import { useMemo, useState, type ReactNode } from "react";
import { api, get, qs, type Analytics, type AnalyticsFilters, type Benchmark } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import IntelNav from "@/components/IntelNav";
import { LineChart, type Series } from "@/components/charts";
import { Legend, MockBadge, StackedFailures, ms } from "@/components/eval";
import { Empty, ErrorBanner, PageHeader, Panel, Td, Th, VerdictBadge, fmt } from "@/components/ui";

type Metric = "mean_score" | "pass_rate" | "latency_p50_ms" | "tokens";
const METRICS: { key: Metric; label: string; fmt: (v: number) => string; min?: number; max?: number }[] = [
  { key: "mean_score", label: "Mean score", fmt: (v) => v.toFixed(2), min: 0, max: 1 }, { key: "pass_rate", label: "Pass rate", fmt: (v) => `${Math.round(v * 100)}%`, min: 0, max: 1 },
  { key: "latency_p50_ms", label: "Latency p50", fmt: (v) => ms(v) }, { key: "tokens", label: "Tokens per trial", fmt: (v) => String(Math.round(v)) },
];
const t = (iso: string) => +new Date(iso);

function Section({ id, title, children, csv, f }: { id: string; title: string; children: ReactNode; csv?: boolean; f: AnalyticsFilters }) {
  return (
    <Panel title={title} className="lg:col-span-2" action={csv ? <a className="text-xs text-accent hover:underline" href={api(`/analytics/report${qs({ ...f, format: "csv", section: id })}`)}>CSV</a> : undefined}>{children}</Panel>
  );
}

export default function AnalyticsPage() {
  const bms = useApi(() => get<Benchmark[]>("/api/v1/benchmarks?limit=200"));
  const [f, setF] = useState<AnalyticsFilters>({});
  const [metric, setMetric] = useState<Metric>("mean_score");
  const [resMetric, setResMetric] = useState<"wall_clock_s" | "sandbox_time_s" | "trials_per_minute">("wall_clock_s");
  const key = qs(f as Record<string, string | undefined>);
  const a = useApi(() => get<Analytics>(`/api/v1/analytics/summary${key}`), 0, [key]);
  const versions = useApi(async () => (f.benchmark_id ? (await get<{ versions: { id: string; version: string }[] }>(`/api/v1/benchmarks/${f.benchmark_id}`)).versions : []), 0, [f.benchmark_id]);
  const set = (k: keyof AnalyticsFilters, v: string) => setF((o) => ({ ...o, [k]: v || undefined, ...(k === "benchmark_id" ? { version_id: undefined } : {}) }));
  const d = a.data;
  const mdef = METRICS.find((m) => m.key === metric)!;
  const modelSeries: Series[] = useMemo(() => (d?.models.series ?? []).map((s) => ({
    key: s.key, label: `${s.key}${s.is_mock ? " (mock)" : ""}`, dashed: s.is_mock,
    points: s.points.map((p) => ({ x: t(p.at), label: `run ${p.run_id.slice(0, 8)} · ${p.n_scored} scored trials`, meta: p.params ? `T=${p.params.temperature}` : undefined,
      y: metric === "tokens" ? (p.n_completed - p.trials_missing_usage > 0 ? (p.tokens_in + p.tokens_out) / (p.n_completed - p.trials_missing_usage) : null) : metric === "latency_p50_ms" ? p.latency_p50_ms : p[metric] })),
  })), [d, metric]);
  const qualitySeries: Series[] = useMemo(() => {
    const by: Record<string, Series> = {};
    for (const p of d?.quality.points ?? []) if (p.findings_total != null) (by[p.benchmark_id] ??= { key: p.benchmark_id, label: p.benchmark, points: [] }).points.push({ x: t(p.at), y: p.findings_total, label: `${p.version} · static ${p.static_verdict}`, meta: p.findings ? Object.entries(p.findings).map(([k, v]) => `${k} ${v}`).join(", ") : undefined });
    return Object.values(by);
  }, [d]);
  const resSeries: Series[] = useMemo(() => [{ key: "evals", label: resMetric.replace(/_/g, " "), points: (d?.resources.evaluations ?? []).filter((r) => r[resMetric] != null).map((r) => ({ x: t(r.at), y: r[resMetric], label: `run ${r.run_id.slice(0, 8)} · ${r.trials} trials${r.contains_mock ? " · mock" : ""}` })) }], [d, resMetric]);
  const regSeries: Series[] = useMemo(() => [
    { key: "reg", label: "regressed tasks", color: "var(--danger)", points: (d?.regressions.comparisons ?? []).map((c) => ({ x: t(c.at), y: c.regressions, label: c.verdict })) },
    { key: "imp", label: "improved tasks", color: "var(--ok)", points: (d?.regressions.comparisons ?? []).map((c) => ({ x: t(c.at), y: c.improvements, label: c.verdict })) }], [d]);
  const cats = useMemo(() => Object.keys(d?.failures.total ?? {}).sort(), [d]);

  if (a.error && !d) return <ErrorBanner error={a.error} />;
  const sel = "rounded border border-line bg-bg px-2 py-1.5 text-xs text-fg";
  const mock = d?.models.series.some((s) => s.is_mock);
  return (
    <>
      <PageHeader title="Analytics" sub="Computed from stored runs, trials, findings, comparisons and gate decisions — nothing is estimated">
        <div className="flex gap-3 text-xs">{(["html", "json"] as const).map((x) => <a key={x} className="rounded border border-line px-3 py-1.5 hover:bg-line/60" href={api(`/analytics/report${qs({ ...f, format: x })}`)}>{x === "html" ? "Download HTML report" : "Download JSON"}</a>)}</div>
      </PageHeader>
      <IntelNav />
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-4 py-3 md:px-8" role="search" aria-label="Analytics filters">
        <label className="flex flex-col gap-1 text-xs text-muted">Benchmark<select aria-label="Benchmark filter" className={`${sel} w-48`} value={f.benchmark_id ?? ""} onChange={(e) => set("benchmark_id", e.target.value)}><option value="">All</option>{(bms.data ?? []).map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></label>
        <label className="flex flex-col gap-1 text-xs text-muted">Version<select aria-label="Version filter" className={`${sel} w-32`} value={f.version_id ?? ""} disabled={!f.benchmark_id} onChange={(e) => set("version_id", e.target.value)}><option value="">All</option>{(versions.data ?? []).map((v) => <option key={v.id} value={v.id}>{v.version}</option>)}</select></label>
        <label className="flex flex-col gap-1 text-xs text-muted">Provider<select aria-label="Provider filter" className={`${sel} w-32`} value={f.provider ?? ""} onChange={(e) => set("provider", e.target.value)}><option value="">All</option>{["mock", "ollama", "openai_compatible", "openai", "anthropic", "gemini"].map((p) => <option key={p}>{p}</option>)}</select></label>
        <label className="flex flex-col gap-1 text-xs text-muted">Model<input aria-label="Model filter" className={`${sel} w-36 font-mono`} placeholder="all" value={f.model ?? ""} onChange={(e) => set("model", e.target.value)} /></label>
        <label className="flex flex-col gap-1 text-xs text-muted">From<input aria-label="Date from" type="date" className={sel} onChange={(e) => set("date_from", e.target.value ? `${e.target.value}T00:00:00Z` : "")} /></label>
        <label className="flex flex-col gap-1 text-xs text-muted">To<input aria-label="Date to" type="date" className={sel} onChange={(e) => set("date_to", e.target.value ? `${e.target.value}T23:59:59Z` : "")} /></label>
        <button className="pb-1.5 text-xs text-muted hover:text-fg" onClick={() => setF({})}>Reset</button>
      </div>
      {!d ? <Empty>Loading…</Empty> : (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 p-4 md:p-8 lg:grid-cols-2">
          <div className="grid gap-px overflow-hidden rounded-md border border-line bg-line sm:grid-cols-3 lg:col-span-2 lg:grid-cols-6" aria-label="Summary">
            {([["Model series", d.models.series.length], ["Evaluation runs", d.resources.evaluations.length], ["Trials analysed", d.failures.trials_considered], ["Comparisons", d.regressions.total], ["Gate decisions", Object.values(d.regressions.gate_decisions).reduce((x, y) => x + y, 0)], ["Versions tracked", d.quality.points.length]] as [string, number][]).map(([l, n]) => (
              <div key={l} className="bg-panel px-4 py-3"><div className="text-xs text-muted">{l}</div><div className="mt-1 font-mono text-2xl">{n}</div></div>))}
          </div>
          {mock && <div role="note" className="rounded-md border border-dashed border-warn/40 bg-warn/10 px-4 py-2 text-xs text-warn lg:col-span-2"><MockBadge /> <strong>Mock-provider data is included.</strong> It is simulated and drawn dashed; do not read it as real model performance.</div>}

          <Section id="models" title="Model performance trends" f={f} csv>
            <div className="flex flex-wrap gap-2 px-4 pt-3" role="radiogroup" aria-label="Metric">{METRICS.map((m) => (
              <button key={m.key} role="radio" aria-checked={metric === m.key} onClick={() => setMetric(m.key)} className={`rounded border px-2 py-1 text-xs ${metric === m.key ? "border-accent text-fg" : "border-line text-muted hover:text-fg"}`}>{m.label}</button>))}</div>
            <LineChart label={`${mdef.label} per evaluation run, by model`} series={modelSeries} yFormat={mdef.fmt} yMin={mdef.min} yMax={mdef.max} xFormat={(v) => fmt(new Date(v).toISOString()).replace(/:\d\d /, " ")} empty="No evaluation runs in range" />
          </Section>
          <Section id="quality" title="Benchmark quality over time" f={f} csv>
            <LineChart label="Static findings per benchmark version" series={qualitySeries} yFormat={(v) => String(Math.round(v))} yMin={0} empty="No QC'd versions in range" />
            <div className="overflow-x-auto"><table className="w-full min-w-[28rem]"><thead><tr><Th>Version</Th><Th>Static</Th><Th>Runtime</Th><Th>Findings</Th></tr></thead><tbody className="divide-y divide-line">
              {d.quality.points.map((p) => <tr key={p.version_id}><Td mono>{p.benchmark} {p.version}</Td><Td><VerdictBadge value={p.static_verdict} /></Td><Td><VerdictBadge value={p.runtime_verdict} /></Td><Td mono>{p.findings_total ?? "—"}</Td></tr>)}</tbody></table></div>
          </Section>

          <Section id="failures" title="Failure distributions" f={f} csv>
            {cats.length === 0 ? <Empty>No completed trials in range.</Empty> : (
              <div className="space-y-3 p-4">
                <div><div className="mb-1 text-xs text-muted">All trials ({d.failures.trials_considered})</div><StackedFailures dist={d.failures.total} /></div>
                {Object.entries(d.failures.by_model).map(([m, dist]) => <div key={m}><div className="mb-1 font-mono text-xs">{m}</div><StackedFailures dist={dist} /></div>)}
                <Legend cats={cats} />
                <div className="text-xs text-muted">By day: {Object.entries(d.failures.by_day).map(([day, dist]) => `${day} (${Object.values(dist).reduce((x, y) => x + y, 0)})`).join(" · ")}</div>
              </div>)}
          </Section>
          <Section id="regressions" title="Regression frequency and gate outcomes" f={f} csv>
            <div className="grid grid-cols-3 gap-px border-b border-line bg-line text-center text-xs">
              {([["Comparisons", d.regressions.total], ["With regression", d.regressions.with_regression], ["Incomparable", d.regressions.incomparable]] as [string, number][]).map(([l, n]) => <div key={l} className="bg-panel p-2"><div className="text-muted">{l}</div><div className="font-mono text-lg">{n}</div></div>)}
            </div>
            <LineChart label="Regressed and improved tasks per stored comparison" series={regSeries} yFormat={(v) => String(Math.round(v))} yMin={0} empty="No stored comparisons in range" />
            <div className="flex flex-wrap gap-2 px-4 pb-4 text-xs">{Object.entries(d.regressions.gate_decisions).map(([k, v]) => <span key={k} className="rounded border border-line px-2 py-0.5 font-mono">{k} ×{v}</span>)}{Object.keys(d.regressions.gate_decisions).length === 0 && <span className="text-muted">No gate decisions in range.</span>}</div>
          </Section>

          <Section id="findings" title="Finding resolution history" f={f} csv>
            {d.findings.benchmarks.length === 0 ? <Empty>Needs at least two QC&apos;d versions of a benchmark.</Empty> : d.findings.benchmarks.map((b) => (
              <div key={b.benchmark_id} className="space-y-2 p-4"><div className="text-xs text-muted">{b.benchmark}</div>
                {b.steps.map((s) => { const tot = Math.max(1, s.new + s.resolved + s.unchanged + s.severity_changed); return (
                  <div key={s.to}><div className="mb-0.5 flex justify-between text-xs"><span className="font-mono">{s.from} → {s.to}</span><span className="text-muted">{s.open_after} open</span></div>
                    <div className="flex h-3 overflow-hidden rounded bg-line" role="img" aria-label={`${s.new} new, ${s.resolved} resolved, ${s.unchanged} unchanged, ${s.severity_changed} re-rated`}>
                      <div style={{ width: `${(s.resolved / tot) * 100}%`, background: "var(--ok)" }} title={`resolved ${s.resolved}`} /><div style={{ width: `${(s.severity_changed / tot) * 100}%`, background: "var(--warn)" }} title={`re-rated ${s.severity_changed}`} />
                      <div style={{ width: `${(s.unchanged / tot) * 100}%`, background: "var(--neutral)" }} title={`unchanged ${s.unchanged}`} /><div style={{ width: `${(s.new / tot) * 100}%`, background: "var(--danger)" }} title={`new ${s.new}`} /></div>
                    <div className="mt-0.5 text-[11px] text-muted"><span style={{ color: "var(--ok)" }}>■</span> resolved {s.resolved} · <span style={{ color: "var(--warn)" }}>■</span> re-rated {s.severity_changed} · <span style={{ color: "var(--neutral)" }}>■</span> unchanged {s.unchanged} · <span style={{ color: "var(--danger)" }}>■</span> new {s.new}</div></div>); })}
              </div>))}
          </Section>
          <Section id="resources" title="Evaluation duration and resource utilisation" f={f} csv>
            <div className="flex flex-wrap gap-2 px-4 pt-3" role="radiogroup" aria-label="Resource metric">{(["wall_clock_s", "sandbox_time_s", "trials_per_minute"] as const).map((m) => (
              <button key={m} role="radio" aria-checked={resMetric === m} onClick={() => setResMetric(m)} className={`rounded border px-2 py-1 text-xs ${resMetric === m ? "border-accent text-fg" : "border-line text-muted hover:text-fg"}`}>{m.replace(/_/g, " ")}</button>))}</div>
            <LineChart label="Resource usage per evaluation run" series={resSeries} yFormat={(v) => v.toFixed(1)} yMin={0} xFormat={(v) => new Date(v).toLocaleTimeString()} empty="No evaluation runs in range" />
            <div className="overflow-x-auto"><table className="w-full min-w-[34rem]"><thead><tr><Th>Run</Th><Th>Wall s</Th><Th>Trials</Th><Th>Sandbox jobs</Th><Th>Peak MB</Th><Th>Tokens in/out</Th></tr></thead><tbody className="divide-y divide-line">
              {d.resources.evaluations.map((r) => <tr key={r.run_id}><Td mono>{r.run_id.slice(0, 8)}{r.contains_mock ? " (mock)" : ""}</Td><Td mono>{r.wall_clock_s ?? "—"}</Td><Td mono>{r.trials}</Td><Td mono>{r.sandbox_jobs}</Td><Td mono>{r.sandbox_peak_memory_mb ?? "—"}</Td><Td mono>{r.tokens_in}/{r.tokens_out}</Td></tr>)}</tbody></table></div>
          </Section>
          <Section id="configs" title="Evaluation configuration comparison" f={f} csv>
            {d.configs.configs.length === 0 ? <Empty>No evaluation data in range.</Empty> : (
              <div className="overflow-x-auto"><table className="w-full min-w-[44rem]" aria-label="Configuration comparison"><thead><tr><Th>Model</Th><Th>Prompt</Th><Th>Params</Th><Th>Runs</Th><Th>Mean score</Th><Th>Pass rate</Th><Th>p50</Th><Th>Data</Th></tr></thead><tbody className="divide-y divide-line">
                {d.configs.configs.map((c, i) => <tr key={i}><Td mono>{c.provider}/{c.model}</Td><Td mono>{c.prompt}</Td><Td mono>{JSON.stringify(c.params)}</Td><Td mono>{c.runs}</Td><Td mono>{c.mean_score ?? "—"}</Td><Td mono>{c.pass_rate ?? "—"}</Td><Td mono>{ms(c.latency_p50_ms)}</Td><Td>{c.is_mock ? <MockBadge /> : <span className="text-xs text-muted">real</span>}</Td></tr>)}</tbody></table></div>)}
          </Section>
        </div>
      )}
    </>
  );
}
