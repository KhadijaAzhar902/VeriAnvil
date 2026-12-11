"use client";
import { Fragment, useMemo, useState } from "react";
import { get, type Benchmark, type BenchmarkDetail, type DiffFinding, type VersionDiff } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import IntelNav from "@/components/IntelNav";
import { Btn, Empty, ErrorBanner, PageHeader, Panel, SEV_BAR, SEV_ORDER, Td, Th, VerdictBadge } from "@/components/ui";

type Kind = "new" | "resolved" | "unchanged" | "severity_changed";
const KIND: Record<Kind, { label: string; tone: string; hint: string }> = {
  new: { label: "New", tone: "border-red-700/60 text-red-300", hint: "present in the candidate only" },
  resolved: { label: "Resolved", tone: "border-emerald-700/60 text-emerald-300", hint: "present in the base only" },
  unchanged: { label: "Unchanged", tone: "border-line text-muted", hint: "same fingerprint and severity in both" },
  severity_changed: { label: "Severity changed", tone: "border-amber-700/60 text-amber-300", hint: "same fingerprint, different severity" },
};
const LEVEL: Record<string, string> = { blocking: "border-red-700/60 bg-red-950/30 text-red-200", attention: "border-amber-700/60 bg-amber-950/20 text-amber-200", positive: "border-emerald-700/60 bg-emerald-950/20 text-emerald-200", info: "border-line bg-bg text-fg" };

function Sev({ v }: { v: string }) {
  return <span className="inline-flex items-center gap-1.5"><span className={`h-1.5 w-1.5 rounded-full ${SEV_BAR[v] ?? "bg-zinc-500"}`} /><span className="font-mono text-xs">{v}</span></span>;
}

function FindingDiff({ diff }: { diff: VersionDiff }) {
  const [kinds, setKinds] = useState<Set<Kind>>(new Set(["new", "resolved", "severity_changed"]));
  const [sev, setSev] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const rows = useMemo(() => (Object.keys(KIND) as Kind[]).filter((k) => kinds.has(k)).flatMap((k) => diff.findings[k].map((f) => ({ ...f, kind: k }))).filter((f) =>
    (!sev || f.severity === sev) && (!q || `${f.rule_id} ${f.message} ${f.task ?? ""} ${f.file ?? ""}`.toLowerCase().includes(q.toLowerCase()))), [diff, kinds, sev, q]);
  const sel = "rounded border border-line bg-bg px-2 py-1 text-xs text-fg";
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
        {(Object.keys(KIND) as Kind[]).map((k) => (
          <button key={k} aria-pressed={kinds.has(k)} title={KIND[k].hint} onClick={() => setKinds((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; })}
            className={`rounded border px-2 py-1 text-xs ${kinds.has(k) ? KIND[k].tone + " bg-line/50" : "border-line text-muted opacity-60"}`}>{KIND[k].label} <span className="font-mono">{diff.counts[k]}</span></button>))}
        <select aria-label="Severity" className={sel} value={sev} onChange={(e) => setSev(e.target.value)}><option value="">Any severity</option>{SEV_ORDER.map((s) => <option key={s}>{s}</option>)}</select>
        <input aria-label="Search findings" placeholder="Search rule, task, file…" className={`${sel} w-52`} value={q} onChange={(e) => setQ(e.target.value)} />
        <span className="ml-auto text-xs text-muted">{rows.length} shown</span>
      </div>
      {rows.length === 0 ? <Empty>No findings match.</Empty> : (
        <div className="overflow-x-auto"><table className="w-full min-w-[40rem]" aria-label="Finding diff">
          <thead><tr><Th>Change</Th><Th>Severity</Th><Th>Rule</Th><Th>Task / file</Th><Th>Message</Th></tr></thead>
          <tbody className="divide-y divide-line">
            {rows.map((f: DiffFinding & { kind: Kind }) => (
              <Fragment key={`${f.kind}-${f.fingerprint}`}>
                <tr className="cursor-pointer align-top hover:bg-line/40" onClick={() => setOpen(open === f.kind + f.fingerprint ? null : f.kind + f.fingerprint)} aria-expanded={open === f.kind + f.fingerprint}>
                  <Td><span className={`rounded border px-1.5 py-0.5 text-[11px] ${KIND[f.kind].tone}`}>{KIND[f.kind].label}</span></Td>
                  <Td>{f.kind === "severity_changed" ? <span className="flex items-center gap-1"><Sev v={f.from_severity!} /> → <Sev v={f.to_severity!} /></span> : <Sev v={f.severity} />}</Td>
                  <Td mono>{f.rule_id}</Td><Td mono>{[f.task, f.file].filter(Boolean).join(" · ") || "—"}</Td><Td className="max-w-md text-xs">{f.message}</Td>
                </tr>
                {open === f.kind + f.fingerprint && (
                  <tr className="bg-bg/60"><td colSpan={5} className="space-y-1 px-4 py-3 text-xs">
                    <div><span className="text-muted">Fingerprint </span><span className="font-mono">{f.fingerprint.slice(0, 16)}…</span> <span className="text-muted">· {f.category} · {f.confidence}</span></div>
                    <div><span className="text-muted">Remediation: </span>{f.remediation}</div>
                  </td></tr>)}
              </Fragment>
            ))}
          </tbody></table></div>)}
    </div>
  );
}

export default function VersionDiffPage() {
  const bms = useApi(async () => {
    const list = await get<Benchmark[]>("/api/v1/benchmarks?limit=200");
    return Promise.all(list.map((b) => get<BenchmarkDetail>(`/api/v1/benchmarks/${b.id}`)));
  });
  const [bid, setBid] = useState("");
  const [base, setBase] = useState("");
  const [cand, setCand] = useState("");
  const [diff, setDiff] = useState<VersionDiff | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const withVersions = (bms.data ?? []).filter((b) => b.versions.length >= 2);
  const versions = (bms.data ?? []).find((b) => b.id === bid)?.versions ?? [];
  async function run() {
    setBusy(true); setErr(null);
    try { setDiff(await get<VersionDiff>(`/api/v1/versions/compare?base=${base}&candidate=${cand}`)); } catch (e) { setErr((e as Error).message); setDiff(null); } finally { setBusy(false); }
  }
  if (bms.error && !bms.data) return <ErrorBanner error={bms.error} />;
  const field = "rounded border border-line bg-bg px-2 py-1.5 text-fg";
  return (
    <>
      <PageHeader title="Version intelligence" sub="What changed between two versions of a benchmark, matched by stable finding fingerprints" />
      <IntelNav />
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 p-4 md:p-8">
        <Panel title="Select versions">
          <div className="flex flex-wrap items-end gap-3 p-4">
            <label className="flex flex-col gap-1 text-xs text-muted">Benchmark
              <select aria-label="Benchmark" className={`${field} w-64`} value={bid} onChange={(e) => { setBid(e.target.value); setBase(""); setCand(""); }}>
                <option value="">Select…</option>{withVersions.map((b) => <option key={b.id} value={b.id}>{b.name} ({b.versions.length} versions)</option>)}</select></label>
            {(["Base version", "Candidate version"] as const).map((l, i) => (
              <label key={l} className="flex flex-col gap-1 text-xs text-muted">{l}
                <select aria-label={l} className={`${field} w-44`} value={i ? cand : base} onChange={(e) => (i ? setCand : setBase)(e.target.value)}>
                  <option value="">Select…</option>{versions.map((v) => <option key={v.id} value={v.id}>{v.version}</option>)}</select></label>))}
            <Btn variant="primary" onClick={run} disabled={!base || !cand || base === cand || busy}>{busy ? "Comparing…" : "Compare versions"}</Btn>
          </div>
          {withVersions.length === 0 && bms.data && <p className="px-4 pb-4 text-xs text-muted">Upload at least two versions of the same benchmark to compare them.</p>}
          {err && <p role="alert" className="px-4 pb-4 text-xs text-red-300">{err}</p>}
        </Panel>
        {diff && (
          <>
            <Panel title={`Impact — ${diff.base.version} → ${diff.candidate.version}`}>
              <ul className="space-y-2 p-4" aria-label="Impact">
                {diff.impact.length === 0 && <li className="text-sm text-muted">No material change detected{diff.identical_content ? " (identical package content)" : ""}.</li>}
                {diff.impact.map((i, n) => (
                  <li key={n} className={`rounded border px-3 py-2 text-sm ${LEVEL[i.level]}`}><span className="mr-2 font-mono text-[10px] uppercase">{i.level}</span>{i.text}
                    {Array.isArray(i.evidence) && i.evidence.length > 0 && typeof i.evidence[0] === "string" && <div className="mt-1 font-mono text-[11px] opacity-80">evidence: {(i.evidence as string[]).slice(0, 12).join(", ")}</div>}</li>))}
              </ul>
              <div className="grid gap-px border-t border-line bg-line text-sm sm:grid-cols-3">
                <div className="bg-panel p-3"><div className="text-xs text-muted">Static verdict</div><div className="mt-1 flex items-center gap-2"><VerdictBadge value={diff.static_verdict.from} /> → <VerdictBadge value={diff.static_verdict.to} /></div></div>
                <div className="bg-panel p-3"><div className="text-xs text-muted">Runtime verdict</div><div className="mt-1 flex items-center gap-2"><VerdictBadge value={diff.runtime.verdict.from} /> → <VerdictBadge value={diff.runtime.verdict.to} /></div></div>
                <div className="bg-panel p-3"><div className="text-xs text-muted">Findings</div><div className="mt-1 font-mono text-xs">+{diff.counts.new} new · −{diff.counts.resolved} resolved · {diff.counts.severity_changed} re-rated · {diff.counts.unchanged} unchanged</div></div>
              </div>
              {diff.missing.length > 0 && <ul className="border-t border-line p-4 text-xs text-amber-300" aria-label="Missing data">{diff.missing.map((m) => <li key={m}>• {m}</li>)}</ul>}
            </Panel>
            <Panel title="Finding diff explorer"><FindingDiff diff={diff} /></Panel>
            <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-2">
              <Panel title="Tasks and rubrics">
                <div className="space-y-3 p-4 text-xs">
                  <p>{diff.tasks.added.length} added · {diff.tasks.removed.length} removed · {diff.tasks.changed.length} changed · {diff.tasks.unchanged.length} unchanged</p>
                  {diff.tasks.added.length > 0 && <p><span className="text-emerald-300">Added:</span> <span className="font-mono">{diff.tasks.added.join(", ")}</span></p>}
                  {diff.tasks.removed.length > 0 && <p><span className="text-red-300">Removed:</span> <span className="font-mono">{diff.tasks.removed.join(", ")}</span></p>}
                  {diff.tasks.changed.map((t) => (
                    <div key={t.task} className="rounded border border-line p-2"><div className="font-mono">{t.task} <span className="text-muted">— {t.changed.join(", ")}</span></div>
                      {t.rubric.map((r) => <div key={r.criterion} className="mt-1 text-muted">rubric <span className="font-mono text-fg">{r.criterion}</span>: {r.change}{r.change === "weight" ? ` ${r.from} → ${r.to}` : r.weight != null ? ` (weight ${r.weight})` : ""}</div>)}</div>))}
                </div>
              </Panel>
              <Panel title="Manifest and runtime">
                <div className="space-y-3 p-4 text-xs">
                  {diff.manifest.length === 0 ? <p className="text-muted">No manifest field changed (apart from tasks).</p> : diff.manifest.map((m) => (
                    <div key={m.field}><span className="font-mono">{m.field}</span><div className="font-mono text-[11px] text-muted">{JSON.stringify(m.from)} → {JSON.stringify(m.to)}</div></div>))}
                  {diff.runtime.tasks.length > 0 && <table className="w-full"><thead><tr><Th>Task</Th><Th>Runtime from</Th><Th>to</Th></tr></thead><tbody className="divide-y divide-line">
                    {diff.runtime.tasks.map((t) => <tr key={t.task}><Td mono>{t.task}</Td><Td><VerdictBadge value={t.from} /></Td><Td><VerdictBadge value={t.to} />{t.changed ? " ⚠" : ""}</Td></tr>)}</tbody></table>}
                </div>
              </Panel>
            </div>
          </>
        )}
      </div>
    </>
  );
}
