"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { get, post, reportUrl, type Finding, type FindingPage, type Run, type RuleCatalogue } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Btn, ConfidenceTag, Empty, ErrorBanner, PageHeader, Panel, SEV_BAR, SEV_ORDER, Status, VerdictBadge, fmt } from "@/components/ui";

const ACTIVE = (s?: string) => s === "queued" || s === "running";
const STEPS = ["queued", "running", "completed"] as const;

function Stepper({ run }: { run: Run }) {
  const failed = run.status === "failed";
  const idx = failed ? 1 : STEPS.indexOf(run.status as (typeof STEPS)[number]);
  const pct = run.progress_total ? Math.round((run.progress_done / run.progress_total) * 100) : 0;
  return (
    <Panel title="Execution">
      <div className="space-y-4 p-4">
        <ol className="flex items-center gap-2" aria-label="Run state">
          {STEPS.map((s, i) => {
            const label = i === 2 && failed ? "failed" : s;
            const done = i < idx || run.status === "completed";
            const current = i === idx && !done;
            return (
              <li key={s} className="flex flex-1 items-center gap-2">
                <span className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[10px] ${
                  done ? "border-emerald-500 bg-emerald-500 text-black" : failed && i === 2 ? "border-red-500 bg-red-500 text-black" : current ? "border-sky-400 text-sky-300" : "border-line text-muted"}`}>
                  {done ? "✓" : failed && i === 2 ? "!" : i + 1}
                </span>
                <span className={`font-mono text-xs ${current || done ? "text-fg" : "text-muted"}`}>{label}</span>
                {i < 2 && <span className="h-px flex-1 bg-line" />}
              </li>
            );
          })}
        </ol>
        {(ACTIVE(run.status) || run.status === "completed") && (
          <div>
            <div className="mb-1 flex justify-between text-xs"><span className="text-muted">rules executed</span><span className="font-mono">{run.progress_done}/{run.progress_total || "?"}</span></div>
            <div className="h-1 rounded bg-line"><div className={`h-1 rounded transition-all ${run.status === "completed" ? "bg-emerald-500" : "bg-sky-400"}`} style={{ width: `${run.status === "completed" ? 100 : pct}%` }} /></div>
          </div>
        )}
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
          <dt className="text-muted">Created</dt><dd>{fmt(run.created_at)}</dd>
          <dt className="text-muted">Started</dt><dd>{fmt(run.started_at)}</dd>
          <dt className="text-muted">Finished</dt><dd>{fmt(run.finished_at)}</dd>
          <dt className="text-muted">Attempts</dt><dd className="font-mono">{run.attempts}</dd>
          <dt className="text-muted">Ruleset</dt><dd className="font-mono">{run.ruleset_version}</dd>
        </dl>
      </div>
    </Panel>
  );
}

export default function RunPage() {
  const { id } = useParams<{ id: string }>();
  const { data: run, error, reload } = useApi(() => get<Run>(`/api/v1/runs/${id}`), (d) => (ACTIVE(d?.status) ? 1000 : 0), [id]);
  const rules = useApi(() => get<RuleCatalogue>("/api/v1/rules"));
  const [sev, setSev] = useState<string[]>([]);
  const [cat, setCat] = useState<string[]>([]);
  const [conf, setConf] = useState<string>("");
  const [q, setQ] = useState("");
  const [qDeb, setQDeb] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => { const t = setTimeout(() => setQDeb(q), 250); return () => clearTimeout(t); }, [q]);

  const completed = run?.status === "completed";
  const query = useMemo(() => {
    const p = new URLSearchParams();
    sev.forEach((s) => p.append("severity", s));
    cat.forEach((c) => p.append("category", c));
    if (conf) p.set("confidence", conf);
    if (qDeb) p.set("q", qDeb);
    p.set("limit", "500");
    return p.toString();
  }, [sev, cat, conf, qDeb]);
  const findings = useApi(() => (completed ? get<FindingPage>(`/api/v1/runs/${id}/findings?${query}`) : Promise.resolve({ total: 0, items: [] } as FindingPage)), 0, [id, query, completed]);

  const items = findings.data?.items ?? [];
  const current: Finding | undefined = items.find((f) => f.id === selected) ?? items[0];
  const ruleMeta = rules.data?.rules.find((r) => r.id === current?.rule_id);
  const toggle = (arr: string[], set: (a: string[]) => void, k: string) => set(arr.includes(k) ? arr.filter((x) => x !== k) : [...arr, k]);

  function onKey(e: React.KeyboardEvent) {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const i = items.findIndex((f) => f.id === current?.id);
    const n = items[Math.min(items.length - 1, Math.max(0, i + (e.key === "ArrowDown" ? 1 : -1)))];
    if (n) { setSelected(n.id); document.getElementById(`f-${n.id}`)?.scrollIntoView({ block: "nearest" }); }
  }

  async function retry() {
    try { await post(`/api/v1/runs/${id}/requeue`); setMsg(null); reload(); } catch (e) { setMsg((e as Error).message); }
  }

  if (error) return <ErrorBanner error={error} />;
  if (!run) return <PageHeader title="Run" sub="Loading…" />;
  const s = run.summary;
  const counts = s.counts;
  const clear = sev.length || cat.length || conf || q;

  return (
    <>
      <PageHeader title={<>{run.benchmark_name ?? "Run"} <span className="font-mono text-sm text-muted">{run.version_label ? `@${run.version_label}` : ""}</span></>}
        sub={<span className="font-mono text-xs">run {run.id} · <Link className="text-accent hover:underline" href={`/benchmarks/${run.benchmark_id}`}>benchmark</Link></span>}>
        <div className="flex flex-wrap gap-2">
          {run.status === "failed" && <Btn variant="primary" onClick={retry}>Retry run</Btn>}
          {completed && <Btn variant="primary" href={reportUrl(run.id)} title="Download the full QC report as JSON">Download JSON report</Btn>}
        </div>
      </PageHeader>

      <div className="space-y-4 p-4 md:p-8">
        {msg && <p role="alert" className="text-red-300">Request failed: {msg}</p>}
        {run.status === "failed" && (
          <div role="alert" className="rounded-md border border-red-900/60 bg-red-950/30 px-4 py-3 text-red-300">
            <p className="font-medium">QC run failed</p><p className="mt-1 font-mono text-xs">{run.error}</p>
          </div>
        )}

        <div className="grid gap-4 lg:grid-cols-3">
          <Stepper run={run} />
          <Panel title="Verdict" className="lg:col-span-2">
            {!completed ? <Empty>{run.status === "failed" ? "No verdict: the run failed." : "Verdict appears when the run completes."}</Empty> : (
              <div className="grid gap-4 p-4 sm:grid-cols-2">
                <div>
                  <VerdictBadge value={run.verdict} size="lg" />
                  <ul className="mt-3 space-y-1 text-xs">
                    {(s.verdict?.reasons ?? []).map((r) => <li key={r} className="font-mono text-muted">• {r}</li>)}
                    {!s.verdict?.reasons?.length && <li className="text-muted">No blocking or review-level findings.</li>}
                  </ul>
                  <p className="mt-3 text-xs text-muted">Policy <span className="font-mono">{s.verdict?.policy_version}</span>. {run.verdict === "GO" && "GO means no defect was detected by static rules; it does not prove correctness."}</p>
                </div>
                <div className="space-y-3">
                  <div>
                    <div className="mb-1 flex justify-between text-xs text-muted"><span>findings by severity (click to filter)</span><span className="font-mono">{counts?.total ?? 0}</span></div>
                    <div className="flex flex-wrap gap-1.5">
                      {SEV_ORDER.map((k) => (counts?.by_severity[k] ? (
                        <button key={k} onClick={() => toggle(sev, setSev, k)} aria-pressed={sev.includes(k)}
                          className={`flex items-center gap-1.5 rounded border px-2 py-1 text-xs transition-colors ${sev.includes(k) ? "border-accent bg-line" : "border-line hover:bg-line/60"}`}>
                          <span className={`h-2 w-2 rounded-full ${SEV_BAR[k]}`} />{k}<span className="font-mono text-muted">{counts.by_severity[k]}</span>
                        </button>) : null))}
                      {!counts?.total && <span className="text-xs text-muted">No findings.</span>}
                    </div>
                  </div>
                  <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
                    <dt className="text-muted">Confirmed / heuristic</dt><dd className="font-mono">{counts?.by_confidence.confirmed ?? 0} / {counts?.by_confidence.heuristic ?? 0}</dd>
                    <dt className="text-muted">Rules executed</dt><dd className="font-mono">{s.rules_executed}{s.rule_errors?.length ? ` (${s.rule_errors.length} crashed)` : ""}</dd>
                    <dt className="text-muted">Tasks analysed</dt><dd className="font-mono">{s.tasks_analyzed}/{s.tasks_total}</dd>
                    <dt className="text-muted" title={s.coverage?.note}>Requirements traced to tests</dt>
                    <dd className="font-mono">{s.coverage?.requirements_total ? `${s.coverage.requirements_annotated}/${s.coverage.requirements_total} (${Math.round((s.coverage.ratio ?? 0) * 100)}%)` : "n/a"}</dd>
                  </dl>
                </div>
              </div>
            )}
          </Panel>
        </div>

        {completed && (
          <Panel title={`Findings explorer · ${findings.data?.total ?? 0}${clear ? " (filtered)" : ""}`}
            action={clear ? <button className="text-xs text-accent hover:underline" onClick={() => { setSev([]); setCat([]); setConf(""); setQ(""); }}>Clear filters</button> : undefined}>
            <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3">
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search message, rule id, file…" aria-label="Search findings"
                className="w-full rounded border border-line bg-bg px-3 py-1.5 outline-none focus:border-accent sm:w-64" />
              <div className="flex rounded border border-line text-xs" role="group" aria-label="Confidence filter">
                {[["", "all"], ["confirmed", "confirmed"], ["heuristic", "heuristic"]].map(([v, l]) => (
                  <button key={l} onClick={() => setConf(v)} aria-pressed={conf === v} className={`px-2.5 py-1.5 ${conf === v ? "bg-line text-fg" : "text-muted hover:text-fg"}`}>{l}</button>
                ))}
              </div>
              <div className="flex flex-wrap gap-1.5" role="group" aria-label="Category filter">
                {Object.entries(counts?.by_category ?? {}).sort().map(([k, n]) => (
                  <button key={k} onClick={() => toggle(cat, setCat, k)} aria-pressed={cat.includes(k)}
                    className={`rounded border px-2 py-1 text-xs ${cat.includes(k) ? "border-accent bg-line" : "border-line text-muted hover:text-fg"}`}>{k} <span className="font-mono">{n}</span></button>
                ))}
              </div>
            </div>

            {items.length === 0 ? <Empty>{findings.data ? "No findings match the current filters." : "Loading…"}</Empty> : (
              <div className="grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
                <ul role="listbox" aria-label="Findings" tabIndex={0} onKeyDown={onKey} className="max-h-[34rem] divide-y divide-line overflow-y-auto border-line focus:outline-none lg:border-r">
                  {items.map((f) => (
                    <li key={f.id} id={`f-${f.id}`} role="option" aria-selected={f.id === current?.id}>
                      <button onClick={() => setSelected(f.id)} className={`block w-full px-4 py-2.5 text-left transition-colors ${f.id === current?.id ? "bg-line" : "hover:bg-line/40"}`}>
                        <div className="flex items-center justify-between gap-2"><Status value={f.severity} /><ConfidenceTag value={f.confidence} /></div>
                        <div className="mt-1 flex items-baseline gap-2"><span className="font-mono text-xs text-accent">{f.rule_id}</span><span className="truncate text-xs text-muted">{f.task_slug ?? "package"}{f.file_path ? ` · ${f.file_path}` : ""}</span></div>
                        <p className="mt-0.5 line-clamp-2 text-[13px]">{f.message}</p>
                      </button>
                    </li>
                  ))}
                </ul>
                {current && (
                  <article className="rise space-y-4 p-4 lg:max-h-[34rem] lg:overflow-y-auto" aria-label="Finding detail" key={current.id}>
                    <header>
                      <div className="flex flex-wrap items-center gap-2"><span className="font-mono text-sm text-accent">{current.rule_id}</span><Status value={current.severity} /><ConfidenceTag value={current.confidence} /></div>
                      <h3 className="mt-1 text-base font-semibold">{current.title}</h3>
                      <p className="mt-1 text-xs text-muted">{current.confidence === "confirmed" ? "Confirmed defect: the condition is objectively present in the package." : "Heuristic warning: a static pattern matched; verify manually before acting."}</p>
                    </header>
                    <section><h4 className="mb-1 text-xs uppercase tracking-wider text-muted">What was found</h4><p>{current.message}</p>
                      <p className="mt-1 font-mono text-xs text-muted">task: {current.task_slug ?? "—"} · file: {current.file_path ?? "—"}</p></section>
                    <section><h4 className="mb-1 text-xs uppercase tracking-wider text-muted">Evidence</h4>
                      <pre className="overflow-x-auto rounded border border-line bg-bg p-3 font-mono text-xs leading-relaxed">{JSON.stringify(current.evidence, null, 2)}</pre></section>
                    <section><h4 className="mb-1 text-xs uppercase tracking-wider text-muted">Recommended remediation</h4><p className="rounded border border-emerald-900/50 bg-emerald-950/20 p-3">{current.remediation}</p></section>
                    {ruleMeta && <section><h4 className="mb-1 text-xs uppercase tracking-wider text-muted">About this rule</h4><p className="text-xs text-muted">{ruleMeta.description}</p></section>}
                    <footer className="flex items-center gap-3 font-mono text-[11px] text-muted">
                      <span title={current.fingerprint}>fingerprint {current.fingerprint.slice(0, 12)}…</span>
                      <button className="hover:text-fg" onClick={() => navigator.clipboard?.writeText(JSON.stringify(current, null, 2))}>copy JSON</button>
                    </footer>
                  </article>
                )}
              </div>
            )}
          </Panel>
        )}
      </div>
    </>
  );
}
