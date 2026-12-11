"use client";
import { API_URL, get, getHealth, type EvalStatus, type ExecStatus } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { ErrorBanner, PageHeader, Panel, Status } from "@/components/ui";

export default function System() {
  const { data, error } = useApi(getHealth, 5000);
  const ex = useApi(() => get<ExecStatus>("/api/v1/execution/status"), 5000);
  const ev = useApi(() => get<EvalStatus>("/api/v1/evaluations/status"), 5000);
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
        <Panel title="Model evaluation">
          <ul className="divide-y divide-line" data-testid="system-evaluations">
            <li className="flex justify-between px-4 py-2.5"><span>eval workers</span><Status value={ev.data ? (ev.data.workers.length ? "ok" : "error: none online") : "…"} /></li>
            <li className="flex justify-between px-4 py-2.5"><span>billable providers</span><span className="font-mono text-xs">{ev.data ? (ev.data.billable_enabled ? "enabled" : "disabled") : "…"}</span></li>
            <li className="flex justify-between px-4 py-2.5"><span>available providers</span><span className="font-mono text-xs">{ev.data ? ev.data.providers.filter((p) => p.available).map((p) => p.id).join(", ") || "none" : "…"}</span></li>
            <li className="flex justify-between px-4 py-2.5"><span>generated-code execution</span><span className="font-mono text-xs text-emerald-300">{ev.data ? `only: ${ev.data.model_code_exec_providers.join(", ") || "none"}` : "…"}</span></li>
            <li className="flex justify-between px-4 py-2.5"><span>evaluation runs</span><span className="font-mono text-xs">{ev.data ? `${ev.data.runs_total} (${ev.data.completed_trials.mock} mock / ${ev.data.completed_trials.real} real trials)` : "…"}</span></li>
          </ul>
        </Panel>
        <p className="font-mono text-xs text-muted">endpoint {API_URL} · version {data?.version ?? "—"}</p>
      </div>
    </>
  );
}
