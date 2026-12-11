"use client";
import { useMemo, useState } from "react";
import { ApiError, api, get, opPost, type Baseline, type Benchmark, type BenchmarkDetail, type EvalRun, type GateListItem, type GateResult, type Policy } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import OperatorToken from "@/components/OperatorToken";
import IntelNav from "@/components/IntelNav";
import { MockBadge, MockBanner } from "@/components/eval";
import { Btn, Empty, ErrorBanner, PageHeader, Panel, Td, Th, fmt } from "@/components/ui";

const TONE: Record<string, string> = {
  PASS: "border-emerald-700/60 bg-emerald-950/40 text-emerald-300", FAIL: "border-red-700/60 bg-red-950/40 text-red-300", INCONCLUSIVE: "border-violet-700/60 bg-violet-950/40 text-violet-300",
};
type F = { section: string; key: string; label: string; kind: "num" | "bool" | "verdicts"; help: string; opts?: string[] };
const FIELDS: F[] = [
  { section: "static", key: "max_critical_findings", label: "Max critical findings", kind: "num", help: "static QC; 0 blocks any critical finding" },
  { section: "static", key: "max_high_findings", label: "Max high findings", kind: "num", help: "static QC" },
  { section: "static", key: "allowed_verdicts", label: "Allowed static verdicts", kind: "verdicts", help: "static QC verdict", opts: ["GO", "REVIEW", "NO-GO"] },
  { section: "runtime", key: "required", label: "Runtime validation required", kind: "bool", help: "needs a completed sandbox validation that passes" },
  { section: "evaluation", key: "min_mean_score", label: "Min mean score (0–1)", kind: "num", help: "per model, scored trials only" },
  { section: "evaluation", key: "min_pass_rate", label: "Min pass rate (0–1)", kind: "num", help: "share of scored trials that fully pass" },
  { section: "evaluation", key: "max_failure_rate", label: "Max failure rate (0–1)", kind: "num", help: "share of scored trials that do not pass" },
  { section: "evaluation", key: "max_provider_error_rate", label: "Max provider-error rate (0–1)", kind: "num", help: "provider/infrastructure errors among completed trials" },
  { section: "evaluation", key: "min_scored_trials", label: "Min scored trials", kind: "num", help: "below this the gate is INCONCLUSIVE, not PASS" },
  { section: "evaluation", key: "max_latency_p95_ms", label: "Max p95 latency (ms)", kind: "num", help: "per model" },
  { section: "evaluation", key: "max_cost_per_trial_usd", label: "Max cost / trial (USD)", kind: "num", help: "unavailable for mock results → INCONCLUSIVE" },
  { section: "regression", key: "max_score_degradation", label: "Max score degradation (0–1)", kind: "num", help: "vs. the default baseline" },
  { section: "regression", key: "max_regressed_tasks", label: "Max regressed tasks", kind: "num", help: "vs. the default baseline" },
];

function CheckRow({ c }: { c: GateResult["checks"][number] }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="rounded border border-line">
      <button className="flex w-full flex-wrap items-center gap-2 px-3 py-2 text-left hover:bg-line/40" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className={`rounded border px-1.5 py-0.5 font-mono text-[11px] ${TONE[c.status]}`}>{c.status}</span>
        <span className="font-mono text-xs">{c.id}</span><span className="min-w-0 flex-1 text-xs text-muted">{c.message}</span>
      </button>
      {open && (
        <div className="space-y-2 border-t border-line bg-bg/60 p-3 text-xs">
          <div className="grid gap-2 sm:grid-cols-2">
            <div><div className="text-muted">Observed</div><pre className="overflow-auto whitespace-pre-wrap font-mono">{JSON.stringify(c.observed, null, 1) ?? "—"}</pre></div>
            <div><div className="text-muted">Threshold</div><pre className="overflow-auto whitespace-pre-wrap font-mono">{JSON.stringify(c.threshold, null, 1)}</pre></div>
          </div>
          {c.evidence.length > 0 && <div><div className="text-muted">Evidence</div><ul className="list-disc pl-4">{c.evidence.map((e, i) => <li key={i} className="font-mono">{typeof e === "string" ? e : JSON.stringify(e)}</li>)}</ul></div>}
        </div>)}
    </li>
  );
}

export default function GatesPage() {
  const policies = useApi(() => get<Policy[]>("/api/v1/quality/policies"));
  const checks = useApi(() => get<GateListItem[]>("/api/v1/quality/checks?limit=50"));
  const runs = useApi(() => get<EvalRun[]>("/api/v1/evaluations/runs?limit=200"));
  const baselines = useApi(() => get<Baseline[]>("/api/v1/regression/baselines"));
  const versions = useApi(async () => {
    const list = await get<Benchmark[]>("/api/v1/benchmarks?limit=200");
    return (await Promise.all(list.map((b) => get<BenchmarkDetail>(`/api/v1/benchmarks/${b.id}`)))).flatMap((b) => b.versions.map((v) => ({ ...v, name: b.name })));
  });
  const [vals, setVals] = useState<Record<string, string>>({});
  const [verd, setVerd] = useState<Record<string, string[]>>({ "static.allowed_verdicts": [] });
  const [name, setName] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [ver, setVer] = useState(""); const [run, setRun] = useState(""); const [bl, setBl] = useState(""); const [pol, setPol] = useState("");
  const [res, setRes] = useState<GateResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const config = useMemo(() => {
    const out: Record<string, Record<string, unknown>> = {};
    for (const f of FIELDS) {
      const k = `${f.section}.${f.key}`;
      let v: unknown;
      if (f.kind === "num") v = vals[k] === undefined || vals[k] === "" ? undefined : Number(vals[k]);
      else if (f.kind === "bool") v = vals[k] === "true" ? true : undefined;
      else v = (verd[k] ?? []).length ? verd[k] : undefined;
      if (v !== undefined) (out[f.section] ??= {})[f.key] = v;
    }
    if (out.runtime && !out.runtime.allowed_verdicts) out.runtime.allowed_verdicts = ["PASS"];
    return out;
  }, [vals, verd]);

  async function save() {
    setMsg(null);
    try { const p = await opPost<Policy>("/quality/policies", { name, config }); setMsg({ ok: true, text: `Saved ${p.name} v${p.version} (immutable; identical content reuses the existing version).` }); policies.reload(); }
    catch (e) { setMsg({ ok: false, text: e instanceof ApiError && e.status === 401 ? "Operator token missing or wrong." : (e as Error).message }); }
  }
  async function check() {
    setBusy(true); setErr(null);
    try {
      const [pn, pv] = pol.split("@");
      setRes(await opPost<GateResult>("/quality/check", { version_id: ver, ...(run ? { eval_run_id: run } : {}), ...(bl ? { baseline_id: bl } : {}), policy_name: pn, policy_version: Number(pv) }));
      checks.reload();
    } catch (e) { setErr(e instanceof ApiError && e.status === 401 ? "Operator token missing or wrong." : (e as Error).message); setRes(null); }
    finally { setBusy(false); }
  }
  async function open(id: string) { try { setRes(await get<GateResult>(`/api/v1/quality/checks/${id}`)); setErr(null); } catch (e) { setErr((e as Error).message); } }

  if (policies.error && !policies.data) return <ErrorBanner error={policies.error} />;
  const field = "rounded border border-line bg-bg px-2 py-1.5 text-fg";
  const runsForVer = (runs.data ?? []).filter((r) => r.status === "completed" && (!ver || r.version_id === ver));
  const cli = `python cli/evalforge_cli.py check --benchmark <slug> --version <label> --policy ${pol ? pol : "standard"}${run ? ` --run-id ${run}` : ""} --github`;
  return (
    <>
      <PageHeader title="Quality gates" sub="Policy-driven PASS / FAIL / INCONCLUSIVE decisions with the evidence behind each check"><OperatorToken /></PageHeader>
      <IntelNav />
      {res?.contains_mock && <MockBanner>This decision uses mock-provider results, which are simulated. It demonstrates the gate; it says nothing about a real model.</MockBanner>}
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 p-4 md:p-8 lg:grid-cols-5">
        <Panel title="Policy configuration" className="lg:col-span-3">
          <div className="space-y-4 p-4">
            {(["static", "runtime", "evaluation", "regression"] as const).map((s) => (
              <fieldset key={s} className="rounded border border-line p-3"><legend className="px-1 text-xs uppercase tracking-wider text-muted">{s}</legend>
                <div className="grid gap-3 sm:grid-cols-2">
                  {FIELDS.filter((f) => f.section === s).map((f) => {
                    const k = `${f.section}.${f.key}`;
                    return (
                      <label key={k} className="flex flex-col gap-1 text-xs text-muted" title={f.help}>{f.label}
                        {f.kind === "num" && <input aria-label={f.label} type="number" min={0} step="any" value={vals[k] ?? ""} onChange={(e) => setVals({ ...vals, [k]: e.target.value })} className={`${field} font-mono`} placeholder="not enforced" />}
                        {f.kind === "bool" && <input aria-label={f.label} type="checkbox" checked={vals[k] === "true"} onChange={(e) => setVals({ ...vals, [k]: e.target.checked ? "true" : "" })} className="h-4 w-4" />}
                        {f.kind === "verdicts" && <span className="flex gap-3">{f.opts!.map((o) => (
                          <span key={o} className="flex items-center gap-1 text-fg"><input aria-label={`${f.label}: ${o}`} type="checkbox" checked={(verd[k] ?? []).includes(o)} onChange={(e) => setVerd({ ...verd, [k]: e.target.checked ? [...(verd[k] ?? []), o] : (verd[k] ?? []).filter((x) => x !== o) })} />{o}</span>))}</span>}
                        <span className="text-[11px] opacity-70">{f.help}</span>
                      </label>);
                  })}
                </div></fieldset>))}
            <details><summary className="cursor-pointer text-xs text-muted">Policy JSON (what is saved)</summary><pre className="mt-2 overflow-auto rounded border border-line bg-bg p-2 font-mono text-xs" aria-label="Policy JSON">{JSON.stringify(config, null, 2)}</pre></details>
            <div className="flex flex-wrap items-center gap-2">
              <input aria-label="Policy name" placeholder="policy name (letters, digits, . _ -)" value={name} onChange={(e) => setName(e.target.value)} className={`${field} w-64`} />
              <Btn variant="primary" onClick={save} disabled={!name.trim() || Object.keys(config).length === 0}>Save policy</Btn>
              {msg && <span role="status" className={`text-xs ${msg.ok ? "text-emerald-300" : "text-red-300"}`}>{msg.text}</span>}
            </div>
          </div>
        </Panel>
        <Panel title="Policies" className="lg:col-span-2">
          {!policies.data ? <Empty>Loading…</Empty> : (
            <ul className="divide-y divide-line">{policies.data.map((p) => (
              <li key={p.id} className="px-4 py-2 text-xs"><div className="flex justify-between"><span className="font-mono">{p.name} v{p.version}</span><span className="text-muted">{p.content_hash.slice(0, 8)}</span></div>
                <div className="text-muted">{Object.entries(p.config).map(([s, c]) => `${s}: ${Object.keys(c).length}`).join(" · ")}</div></li>))}</ul>)}
        </Panel>

        <Panel title="Run a gate" className="lg:col-span-5">
          <div className="space-y-3 p-4">
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex flex-col gap-1 text-xs text-muted">Benchmark version
                <select aria-label="Gate version" className={`${field} w-64`} value={ver} onChange={(e) => { setVer(e.target.value); setRun(""); }}>
                  <option value="">Select…</option>{(versions.data ?? []).map((v) => <option key={v.id} value={v.id}>{v.name} @ {v.version}</option>)}</select></label>
              <label className="flex flex-col gap-1 text-xs text-muted">Evaluation run
                <select aria-label="Gate evaluation run" className={`${field} w-64`} value={run} onChange={(e) => setRun(e.target.value)}>
                  <option value="">Latest completed</option>{runsForVer.map((r) => <option key={r.id} value={r.id}>{r.id.slice(0, 8)} · {r.config.eval.models.length}×{r.config.eval.trials}{r.contains_mock_results ? " · MOCK" : ""}</option>)}</select></label>
              <label className="flex flex-col gap-1 text-xs text-muted">Baseline
                <select aria-label="Gate baseline" className={`${field} w-56`} value={bl} onChange={(e) => setBl(e.target.value)}>
                  <option value="">Default baseline</option>{(baselines.data ?? []).map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></label>
              <label className="flex flex-col gap-1 text-xs text-muted">Policy
                <select aria-label="Gate policy" className={`${field} w-48`} value={pol} onChange={(e) => setPol(e.target.value)}>
                  <option value="">Select…</option>{(policies.data ?? []).map((p) => <option key={p.id} value={`${p.name}@${p.version}`}>{p.name} v{p.version}</option>)}</select></label>
              <Btn variant="primary" onClick={check} disabled={!ver || !pol || busy}>{busy ? "Checking…" : "Evaluate gate"}</Btn>
            </div>
            {err && <p role="alert" className="text-xs text-red-300">{err}</p>}
            <p className="font-mono text-[11px] text-muted" aria-label="CLI equivalent">CLI: {cli}</p>
          </div>
          {res && (
            <div className="border-t border-line p-4" data-testid="gate-result">
              <div className="mb-3 flex flex-wrap items-center gap-3">
                <span className={`rounded border px-3 py-1 font-mono text-xl font-semibold ${TONE[res.decision]}`} data-testid="gate-decision">{res.decision}</span>
                <div className="text-sm"><p>{res.summary}</p><p className="text-xs text-muted">policy {res.policy.name}{res.policy.version ? ` v${res.policy.version}` : ""} · version {res.version.version} · {res.counts.PASS} pass · {res.counts.FAIL} fail · {res.counts.INCONCLUSIVE} inconclusive{res.regression_verdict ? ` · regression: ${res.regression_verdict}` : ""}</p></div>
                {res.id && <span className="ml-auto flex gap-3 text-xs">{(["json", "html", "csv"] as const).map((f) => <a key={f} className="text-accent hover:underline" href={api(`/quality/checks/${res.id}/report?format=${f}`)}>{f.toUpperCase()}</a>)}</span>}
              </div>
              <ul className="space-y-1.5" aria-label="Checks">{res.checks.map((c) => <CheckRow key={c.id} c={c} />)}</ul>
            </div>)}
        </Panel>

        <Panel title="Decision history" className="lg:col-span-5">
          {!checks.data ? <Empty>Loading…</Empty> : checks.data.length === 0 ? <Empty>No gate decisions recorded yet.</Empty> : (
            <div className="overflow-x-auto"><table className="w-full min-w-[40rem]"><thead><tr><Th>When</Th><Th>Decision</Th><Th>Policy</Th><Th>Version</Th><Th>Summary</Th><Th>Data</Th><Th /></tr></thead><tbody className="divide-y divide-line">
              {checks.data.map((c) => (
                <tr key={c.id} className="hover:bg-line/40"><Td>{fmt(c.created_at)}</Td><Td><span className={`rounded border px-1.5 py-0.5 font-mono text-[11px] ${TONE[c.decision]}`}>{c.decision}</span></Td>
                  <Td mono>{c.policy}{c.policy_version ? ` v${c.policy_version}` : ""}</Td><Td mono>{c.version?.version ?? "—"}</Td><Td className="max-w-xs truncate text-xs text-muted" >{c.summary}</Td>
                  <Td>{c.contains_mock ? <MockBadge /> : <span className="text-xs text-muted">real</span>}</Td><Td><button className="text-xs text-accent hover:underline" onClick={() => open(c.id)}>Open</button></Td></tr>))}</tbody></table></div>)}
        </Panel>
      </div>
    </>
  );
}
