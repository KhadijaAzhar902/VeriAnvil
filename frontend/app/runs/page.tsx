"use client";
import { get, type Run } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Empty, ErrorBanner, PageHeader, Panel, Status, Td, Th, fmt } from "@/components/ui";

export default function Runs() {
  const { data, error } = useApi(() => get<Run[]>("/api/v1/runs"), 5000);
  if (error) return <ErrorBanner error={error} />;
  return (
    <>
      <PageHeader title="Runs" sub="Evaluation run history. Runs stay queued until the executor lands in Phase 3." />
      <div className="p-8">
        <Panel>
          {!data?.length ? <Empty>No runs yet.</Empty> : (
            <table className="w-full">
              <thead><tr><Th>Run</Th><Th>Benchmark</Th><Th>Kind</Th><Th>Status</Th><Th>Model</Th><Th>Created</Th></tr></thead>
              <tbody className="divide-y divide-line">
                {data.map((r) => (
                  <tr key={r.id}><Td mono>{r.id.slice(0, 8)}</Td><Td mono>{r.benchmark_id.slice(0, 8)}</Td><Td mono>{r.kind}</Td>
                    <Td><Status value={r.status} /></Td><Td mono>{r.model_name ?? "—"}</Td><Td>{fmt(r.created_at)}</Td></tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
      </div>
    </>
  );
}
