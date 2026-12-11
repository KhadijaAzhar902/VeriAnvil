"use client";
import { get, type Overview } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { BarList, Empty, ErrorBanner, PageHeader, Panel, Status, Td, Th, fmt } from "@/components/ui";

export default function Dashboard() {
  const { data, error } = useApi(() => get<Overview>("/api/v1/stats/overview"), 5000);
  if (error) return <ErrorBanner error={error} />;
  if (!data) return <PageHeader title="Overview" sub="Loading…" />;

  const stats: [string, number][] = [
    ["Benchmarks", data.benchmarks], ["Tasks", data.tasks], ["Runs", data.runs],
    ["Findings", data.findings], ["Execution results", data.execution_results],
  ];
  return (
    <>
      <PageHeader title="Overview" sub="Live counts from the EvalForge database" />
      <div className="space-y-4 p-8">
        <div className="grid grid-cols-5 gap-px overflow-hidden rounded-md border border-line bg-line">
          {stats.map(([label, n]) => (
            <div key={label} className="bg-panel px-4 py-3">
              <div className="text-xs text-muted">{label}</div>
              <div className="mt-1 font-mono text-2xl">{n}</div>
            </div>
          ))}
        </div>
        <div className="grid grid-cols-3 gap-4">
          <Panel title="Runs by status"><BarList items={data.runs_by_status} empty="No runs yet" /></Panel>
          <Panel title="Findings by severity"><BarList items={data.findings_by_severity} empty="No findings yet (QC engine arrives in Phase 2)" /></Panel>
          <Panel title="Findings by category"><BarList items={data.findings_by_category} empty="No findings yet" /></Panel>
        </div>
        <Panel title="Recent runs">
          {data.recent_runs.length === 0 ? <Empty>No runs yet. Create a benchmark, then queue a run.</Empty> : (
            <table className="w-full">
              <thead><tr><Th>Run</Th><Th>Kind</Th><Th>Status</Th><Th>Created</Th></tr></thead>
              <tbody className="divide-y divide-line">
                {data.recent_runs.map((r) => (
                  <tr key={r.id}><Td mono>{r.id.slice(0, 8)}</Td><Td mono>{r.kind}</Td><Td><Status value={r.status} /></Td><Td>{fmt(r.created_at)}</Td></tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
      </div>
    </>
  );
}
