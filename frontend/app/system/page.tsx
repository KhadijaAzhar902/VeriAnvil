"use client";
import { API_URL, get, getHealth, type ExecStatus } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { ErrorBanner, PageHeader, Panel, Status } from "@/components/ui";

export default function System() {
  const { data, error } = useApi(getHealth, 5000);
  const ex = useApi(() => get<ExecStatus>("/api/v1/execution/status"), 5000);
  if (error) return <ErrorBanner error={error} />;
  return (
    <>
      <PageHeader title="System" sub="Backend dependency health (GET /health/ready)" />
      <div className="max-w-xl space-y-4 p-8">
        <Panel title="Services">
          <ul className="divide-y divide-line">
            <li className="flex justify-between px-4 py-2.5"><span>api</span><Status value={data ? "ok" : "…"} /></li>
            {data && Object.entries(data.checks).map(([k, v]) => (
              <li key={k} className="flex justify-between px-4 py-2.5"><span>{k}</span><Status value={v} /></li>
            ))}
          </ul>
        </Panel>
        <Panel title="Sandboxed execution">
          <ul className="divide-y divide-line">
            <li className="flex justify-between px-4 py-2.5"><span>exec workers</span><Status value={ex.data ? (ex.data.workers.length ? "ok" : "error: none online") : "…"} /></li>
            <li className="flex justify-between px-4 py-2.5"><span>capacity</span><span className="font-mono text-xs">{ex.data ? `${ex.data.capacity.slots} slots · ${ex.data.capacity.cpu_milli / 1000} cpu · ${ex.data.capacity.mem_mb} MB` : "…"}</span></li>
            <li className="flex justify-between px-4 py-2.5"><span>control endpoints</span><span className="font-mono text-xs">{ex.data ? (ex.data.control_configured ? "token required" : "disabled") : "…"}</span></li>
            <li className="flex justify-between px-4 py-2.5"><span>uploaded-code execution</span><span className="font-mono text-xs text-emerald-300">{ex.data?.untrusted_execution ?? "…"}</span></li>
          </ul>
        </Panel>
        <p className="font-mono text-xs text-muted">endpoint {API_URL} · version {data?.version ?? "—"}</p>
      </div>
    </>
  );
}
