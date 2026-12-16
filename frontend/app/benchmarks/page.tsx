"use client";
import Link from "next/link";
import { useState } from "react";
import { get, type Benchmark } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import UploadZone from "@/components/UploadZone";
import { Empty, ErrorBanner, PageHeader, Panel, Td, Th, VerdictBadge, fmt } from "@/components/ui";

export default function Benchmarks() {
  const { data, error, reload } = useApi(() => get<Benchmark[]>("/api/v1/benchmarks"), 4000);
  const [q, setQ] = useState("");
  const shown = data?.filter((b) => `${b.name} ${b.slug ?? ""} ${b.verdict ?? ""}`.toLowerCase().includes(q.trim().toLowerCase()));
  if (error) return <ErrorBanner error={error} />;
  return (
    <>
      <PageHeader title="Benchmarks" sub="Upload packages; each upload becomes an immutable, checksummed version that is QC'd automatically" />
      <div className="space-y-6 p-4 md:p-8">
        <UploadZone onDone={reload} />
        <input aria-label="Search benchmarks" placeholder="Search name or verdict…" value={q} onChange={(e) => setQ(e.target.value)} className="w-64 rounded border border-line bg-bg px-2 py-1.5 text-xs outline-none focus:border-accent" />
        <Panel className="overflow-x-auto">
          {!data || !shown ? <Empty>Loading…</Empty> : !data.length ? <Empty>No benchmarks yet. Drop a package above, or try the synthetic samples in <span className="font-mono">samples/</span>.</Empty> : !shown.length ? <Empty>No benchmarks match.</Empty> : (
            <table className="w-full min-w-[40rem]">
              <thead><tr><Th>Benchmark</Th><Th>Latest</Th><Th>Versions</Th><Th>Tasks</Th><Th>QC runs</Th><Th>Verdict</Th><Th>Created</Th></tr></thead>
              <tbody className="divide-y divide-line">
                {shown.map((b) => (
                  <tr key={b.id} className="hover:bg-line/40">
                    <Td><Link className="font-medium hover:text-accent" href={`/benchmarks/${b.id}`}>{b.name}</Link><div className="font-mono text-xs text-muted">{b.slug ?? "legacy (no package)"}</div></Td>
                    <Td mono>{b.version}</Td><Td mono>{b.version_count}</Td><Td mono>{b.task_count}</Td><Td mono>{b.run_count}</Td>
                    <Td><VerdictBadge value={b.verdict} /></Td><Td>{fmt(b.created_at)}</Td>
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
