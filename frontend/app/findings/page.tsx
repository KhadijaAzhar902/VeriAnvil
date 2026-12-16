"use client";
import Link from "next/link";
import { useState } from "react";
import { get, type Finding } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { ConfidenceTag, Empty, ErrorBanner, PageHeader, Panel, Status, Td, Th, fmt } from "@/components/ui";

export default function Findings() {
  const { data, error } = useApi(() => get<Finding[]>("/api/v1/findings?limit=200"), 5000);
  const [q, setQ] = useState("");
  const [sev, setSev] = useState("");
  const needle = q.trim().toLowerCase();
  const shown = data?.filter((f) => (!sev || f.severity === sev) && (!needle || `${f.rule_id} ${f.message} ${f.file_path ?? ""}`.toLowerCase().includes(needle)));
  if (error) return <ErrorBanner error={error} />;
  return (
    <>
      <PageHeader title="Findings" sub="Most recent findings across all runs. Open a run for the full explorer with filters, evidence and remediation." />
      <div className="space-y-3 p-4 md:p-8">
        <div className="flex flex-wrap items-center gap-2">
          <input aria-label="Search findings" placeholder="Search rule, message or file…" value={q} onChange={(e) => setQ(e.target.value)} className="w-64 rounded border border-line bg-bg px-2 py-1.5 text-xs outline-none focus:border-accent" />
          <select aria-label="Filter severity" value={sev} onChange={(e) => setSev(e.target.value)} className="rounded border border-line bg-bg px-2 py-1.5 text-xs outline-none focus:border-accent">
            <option value="">All severities</option>
            {["critical", "high", "medium", "low", "info"].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          {shown && <span className="text-xs text-muted">{shown.length} of {data?.length} shown</span>}
        </div>
        <Panel className="overflow-x-auto">
          {!data || !shown ? <Empty>Loading…</Empty> : !data.length ? <Empty>No findings yet.</Empty> : !shown.length ? <Empty>No findings match.</Empty> : (
            <table className="w-full min-w-[48rem]">
              <thead><tr><Th>Severity</Th><Th>Rule</Th><Th>Confidence</Th><Th>Message</Th><Th>Run</Th><Th>Created</Th></tr></thead>
              <tbody className="divide-y divide-line">
                {shown.map((f) => (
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
