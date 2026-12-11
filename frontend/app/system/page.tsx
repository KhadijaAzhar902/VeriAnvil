"use client";
import { API_URL, getHealth } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { ErrorBanner, PageHeader, Panel, Status } from "@/components/ui";

export default function System() {
  const { data, error } = useApi(getHealth, 5000);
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
        <p className="font-mono text-xs text-muted">endpoint {API_URL} · version {data?.version ?? "—"}</p>
      </div>
    </>
  );
}
