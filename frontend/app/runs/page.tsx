"use client";
import Link from "next/link";
import { get, type Run } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Empty, ErrorBanner, PageHeader, Panel, Status, Td, Th, VerdictBadge, fmt } from "@/components/ui";

export default function Runs() {
  const { data, error } = useApi(() => get<Run[]>("/api/v1/runs"), (d) => (d?.some((r) => r.status === "queued" || r.status === "running") ? 1500 : 5000));
  if (error) return <ErrorBanner error={error} />;
  return (
    <>
      <PageHeader title="Runs" sub="QC run history (persistent). Status: queued → running → completed | failed" />
      <div className="p-4 md:p-8">
        <Panel className="overflow-x-auto">
          {!data ? <Empty>Loading…</Empty> : !data.length ? <Empty>No runs yet. Upload a package to start one.</Empty> : (
            <table className="w-full min-w-[44rem]">
              <thead><tr><Th>Run</Th><Th>Benchmark</Th><Th>Status</Th><Th>Progress</Th><Th>Verdict</Th><Th>Attempts</Th><Th>Created</Th></tr></thead>
              <tbody className="divide-y divide-line">
                {data.map((r) => (
                  <tr key={r.id} className="hover:bg-line/40">
                    <Td mono><Link className="text-accent hover:underline" href={`/runs/${r.id}`}>{r.id.slice(0, 8)}</Link></Td>
                    <Td>{r.benchmark_name ?? "—"} <span className="font-mono text-xs text-muted">{r.version_label ? `@${r.version_label}` : ""}</span></Td>
                    <Td><Status value={r.status} /></Td>
                    <Td mono>{r.progress_total ? `${r.progress_done}/${r.progress_total}` : "—"}</Td>
                    <Td><VerdictBadge value={r.verdict} /></Td><Td mono>{r.attempts}</Td><Td>{fmt(r.created_at)}</Td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
      </div>
    </>
  );
}
