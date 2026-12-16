"use client";
import Link from "next/link";
import { get, type EvalStatus, type Overview } from "@/lib/api";
import { DEMO } from "@/lib/demo";
import { useApi } from "@/lib/useApi";
import { MockBadge } from "@/components/eval";
import { BarList, Empty, ErrorBanner, PageHeader, Panel, SEV_ORDER, Status, Td, Th, VerdictBadge, fmt } from "@/components/ui";

const VERDICT_BAR: Record<string, string> = { GO: "bg-ok", REVIEW: "bg-warn", "NO-GO": "bg-danger" };

export default function Dashboard() {
  const { data, error } = useApi(() => get<Overview>("/api/v1/stats/overview"), 3000);
  const ev = useApi(() => get<EvalStatus>("/api/v1/evaluations/status"), 6000);
  if (error) return <ErrorBanner error={error} />;
  if (!data) return <PageHeader title="Overview" sub="Loading…" />;

  const stats: [string, number][] = [
    ["Benchmarks", data.benchmarks], ["Versions", data.versions], ["Tasks", data.tasks], ["QC runs", data.runs], ["Findings", data.findings],
  ];
  const verdictTotal = data.verdicts.reduce((a, v) => a + v.count, 0);
  const sev = [...data.findings_by_severity].sort((a, b) => SEV_ORDER.indexOf(a.key) - SEV_ORDER.indexOf(b.key));

  return (
    <>
      <PageHeader title="Overview" sub={DEMO ? "Synthetic sample data, recorded from the real engine" : "Live counts from the VeriAnvil database"} />
      <div className="space-y-4 p-4 md:p-8">
        <div className="grid grid-cols-2 gap-px overflow-hidden rounded-md border border-line bg-line sm:grid-cols-3 lg:grid-cols-5">
          {stats.map(([label, n]) => (
            <div key={label} className="bg-panel px-4 py-3">
              <div className="text-xs text-muted">{label}</div>
              <div className="mt-1 font-mono text-2xl">{n}</div>
            </div>
          ))}
        </div>

        <Panel title="Model evaluations" action={<Link className="text-xs text-accent hover:underline" href="/evaluations">Evaluations →</Link>}>
          {!ev.data ? <Empty>Loading…</Empty> : ev.data.runs_total === 0 ? <Empty>No evaluations yet. <Link className="text-accent hover:underline" href="/evaluations">Configure one</Link>.</Empty> : (
            <div className="grid gap-4 p-4 md:grid-cols-3" data-testid="overview-evaluations">
              <div>
                <div className="text-xs text-muted">Runs</div>
                <div className="mt-1 font-mono text-2xl">{ev.data.runs_total}</div>
                <div className="mt-1 font-mono text-xs text-muted">{Object.entries(ev.data.runs_by_status).map(([k, v]) => `${k} ${v}`).join(" · ")}</div>
                {ev.data.latest_run && <div className="mt-2 text-xs">Latest: <Link className="font-mono text-accent hover:underline" href={`/evaluations/${ev.data.latest_run.id}`}>{ev.data.latest_run.id.slice(0, 8)}</Link> <Status value={ev.data.latest_run.status} /> {ev.data.latest_run.contains_mock && <MockBadge />}</div>}
              </div>
              <div>
                <div className="text-xs text-muted">Completed trials</div>
                <div className="mt-1 flex items-center gap-2 font-mono text-sm"><MockBadge /> {ev.data.completed_trials.mock} · real {ev.data.completed_trials.real}</div>
                <div className="mt-2 text-xs text-muted">Billable providers {ev.data.billable_enabled ? "enabled" : "disabled"} · generated code runs only for: {ev.data.model_code_exec_providers.join(", ") || "none"}</div>
              </div>
              <BarList items={Object.entries(ev.data.trials_by_category).map(([k, v]) => ({ key: k, count: v }))} empty="No completed trials" />
            </div>)}
        </Panel>

        <div className="grid gap-4 lg:grid-cols-3">
          <Panel title="Runtime validation (sandboxed)" action={<Link className="text-xs text-accent hover:underline" href="/executions">Executions →</Link>}>
            {data.runtime_verdicts.length === 0 ? <Empty>No runtime validation yet.</Empty> : (
              <ul className="space-y-2 p-4">
                {data.runtime_verdicts.map((v) => <li key={v.key} className="flex items-center justify-between"><VerdictBadge value={v.key} /><span className="font-mono text-xs text-muted">{v.count} version{v.count > 1 ? "s" : ""}</span></li>)}
                <li className="border-t border-line pt-2 text-xs text-muted">Jobs by outcome: {data.job_outcomes.map((o) => `${o.key} ${o.count}`).join(" · ") || "—"}</li>
              </ul>
            )}
          </Panel>
          <Panel title="Package verdicts">
            {verdictTotal === 0 ? <Empty>No QC verdicts yet. <Link className="text-accent hover:underline" href="/benchmarks">Upload a package</Link>.</Empty> : (
              <div className="p-4">
                <div className="flex h-2.5 overflow-hidden rounded bg-line" role="img" aria-label="verdict distribution">
                  {data.verdicts.map((v) => <div key={v.key} className={`grow ${VERDICT_BAR[v.key]}`} style={{ width: `${(v.count / verdictTotal) * 100}%` }} title={`${v.key}: ${v.count}`} />)}
                </div>
                <ul className="mt-3 space-y-1.5">
                  {data.verdicts.map((v) => <li key={v.key} className="flex items-center justify-between"><VerdictBadge value={v.key} /><span className="font-mono text-xs text-muted">{v.count} version{v.count > 1 ? "s" : ""}</span></li>)}
                </ul>
              </div>
            )}
          </Panel>
          <Panel title="Findings by severity"><BarList items={sev} empty="No findings yet" /></Panel>
          <Panel title="Runs by status"><BarList items={data.runs_by_status} empty="No runs yet" /></Panel>
        </div>

        <div className="grid gap-4 lg:grid-cols-3">
          <Panel title="Most frequent rules" className="lg:col-span-1">
            {data.top_rules.length === 0 ? <Empty>No findings yet</Empty> : (
              <ul className="divide-y divide-line">
                {data.top_rules.map((r) => (
                  <li key={r.key} className="flex items-center justify-between px-4 py-2"><span className="font-mono text-xs">{r.key}</span><span className="font-mono text-xs text-muted">{r.count}</span></li>
                ))}
              </ul>
            )}
          </Panel>
          <Panel title="Recent runs" className="overflow-x-auto lg:col-span-2">
            {data.recent_runs.length === 0 ? <Empty>No runs yet.</Empty> : (
              <table className="w-full min-w-[32rem]">
                <thead><tr><Th>Benchmark</Th><Th>Status</Th><Th>Verdict</Th><Th>Created</Th></tr></thead>
                <tbody className="divide-y divide-line">
                  {data.recent_runs.map((r) => (
                    <tr key={r.id} className="hover:bg-line/40">
                      <Td><Link className="hover:text-accent" href={`/runs/${r.id}`}>{r.benchmark_name ?? r.benchmark_id.slice(0, 8)} <span className="font-mono text-xs text-muted">{r.version_label ? `@${r.version_label}` : ""}</span></Link></Td>
                      <Td><Status value={r.status} /></Td><Td><VerdictBadge value={r.verdict} /></Td><Td>{fmt(r.created_at)}</Td>
                    </tr>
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
