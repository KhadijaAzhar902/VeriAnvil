"use client";
import Link from "next/link";
import { get, type Finding } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { ConfidenceTag, Empty, ErrorBanner, PageHeader, Panel, Status, Td, Th, fmt } from "@/components/ui";

export default function Findings() {
  const { data, error } = useApi(() => get<Finding[]>("/api/v1/findings?limit=200"), 5000);
  if (error) return <ErrorBanner error={error} />;
  return (
    <>
      <PageHeader title="Findings" sub="Most recent findings across all runs. Open a run for the full explorer with filters, evidence and remediation." />
      <div className="p-4 md:p-8">
        <Panel className="overflow-x-auto">
          {!data ? <Empty>Loading…</Empty> : !data.length ? <Empty>No findings yet.</Empty> : (
            <table className="w-full min-w-[48rem]">
              <thead><tr><Th>Severity</Th><Th>Rule</Th><Th>Confidence</Th><Th>Message</Th><Th>Run</Th><Th>Created</Th></tr></thead>
              <tbody className="divide-y divide-line">
                {data.map((f) => (
                  <tr key={f.id} className="hover:bg-line/40">
                    <Td><Status value={f.severity} /></Td><Td mono>{f.rule_id}</Td><Td><ConfidenceTag value={f.confidence} /></Td>
                    <Td className="max-w-md truncate">{f.message}</Td>
                    <Td mono><Link className="text-accent hover:underline" href={`/runs/${f.run_id}`}>{f.run_id.slice(0, 8)}</Link></Td><Td>{fmt(f.created_at)}</Td>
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
