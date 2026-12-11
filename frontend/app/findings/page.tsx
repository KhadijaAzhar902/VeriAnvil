"use client";
import { get, type Finding } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Empty, ErrorBanner, PageHeader, Panel, Status, Td, Th, fmt } from "@/components/ui";

export default function Findings() {
  const { data, error } = useApi(() => get<Finding[]>("/api/v1/findings"), 5000);
  if (error) return <ErrorBanner error={error} />;
  return (
    <>
      <PageHeader title="Findings" sub="Defects reported by QC, oracle and evaluation runs" />
      <div className="p-8">
        <Panel>
          {!data?.length ? <Empty>No findings. The QC engine is not implemented yet (Phase 2).</Empty> : (
            <table className="w-full">
              <thead><tr><Th>Severity</Th><Th>Category</Th><Th>Code</Th><Th>Message</Th><Th>Created</Th></tr></thead>
              <tbody className="divide-y divide-line">
                {data.map((f) => (
                  <tr key={f.id}><Td><Status value={f.severity} /></Td><Td mono>{f.category}</Td><Td mono>{f.code}</Td><Td>{f.message}</Td><Td>{fmt(f.created_at)}</Td></tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
      </div>
    </>
  );
}
