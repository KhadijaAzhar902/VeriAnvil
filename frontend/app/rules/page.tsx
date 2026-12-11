"use client";
import { useState } from "react";
import { get, type RuleCatalogue } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { ConfidenceTag, ErrorBanner, PageHeader, Panel, Status } from "@/components/ui";

export default function Rules() {
  const { data, error } = useApi(() => get<RuleCatalogue>("/api/v1/rules"));
  const [open, setOpen] = useState<string | null>(null);
  const [q, setQ] = useState("");
  if (error) return <ErrorBanner error={error} />;
  if (!data) return <PageHeader title="Rules" sub="Loading…" />;
  const rules = data.rules.filter((r) => `${r.id} ${r.title} ${r.category}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <>
      <PageHeader title="QC rules" sub={<>Ruleset <span className="font-mono">{data.ruleset_version}</span> · verdict policy <span className="font-mono">{data.verdict_policy}</span> · {data.rules.length} rules</>}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter rules…" aria-label="Filter rules"
          className="w-full rounded border border-line bg-bg px-3 py-1.5 outline-none focus:border-accent sm:w-64" />
      </PageHeader>
      <div className="p-4 md:p-8">
        <Panel>
          <ul className="divide-y divide-line">
            {rules.map((r) => (
              <li key={r.id}>
                <button onClick={() => setOpen(open === r.id ? null : r.id)} aria-expanded={open === r.id}
                  className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5 text-left hover:bg-line/40">
                  <span className="w-24 shrink-0 font-mono text-xs">{r.id}</span>
                  <span className="min-w-0 flex-1">{r.title}</span>
                  <span className="font-mono text-xs text-muted">{r.category}</span>
                  <Status value={r.severity} /><ConfidenceTag value={r.confidence} />
                </button>
                {open === r.id && (
                  <div className="rise space-y-2 bg-bg/60 px-4 py-3 text-sm">
                    <p>{r.description}</p>
                    <p><span className="text-muted">Remediation: </span>{r.remediation}</p>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </Panel>
        <h2 className="mb-2 mt-8 text-xs font-medium uppercase tracking-wider text-muted">Runtime validation rules ({data.runtime_rules.length}) — produced by sandboxed oracle runs</h2>
        <Panel>
          <ul className="divide-y divide-line">
            {data.runtime_rules.filter((r) => `${r.id} ${r.title} ${r.category}`.toLowerCase().includes(q.toLowerCase())).map((r) => (
              <li key={r.id}>
                <button onClick={() => setOpen(open === r.id ? null : r.id)} aria-expanded={open === r.id}
                  className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5 text-left hover:bg-line/40">
                  <span className="w-24 shrink-0 font-mono text-xs">{r.id}</span><span className="min-w-0 flex-1">{r.title}</span>
                  <span className="font-mono text-xs text-muted">{r.category}</span><Status value={r.severity} />
                </button>
                {open === r.id && <div className="rise space-y-2 bg-bg/60 px-4 py-3 text-sm"><p>{r.description}</p><p><span className="text-muted">Remediation: </span>{r.remediation}</p></div>}
              </li>
            ))}
          </ul>
        </Panel>
        <p className="mt-4 max-w-3xl text-xs text-muted">
          <b>Confirmed</b> = an objectively present condition (e.g. a referenced file is missing). <b>Heuristic</b> = a static pattern that needs human judgement; heuristics never exceed
          severity <i>high</i> and can raise a REVIEW but never a NO-GO on their own. QC is static analysis: it does not execute code and cannot prove semantic correctness.
        </p>
      </div>
    </>
  );
}
