"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";
import { ApiError, execPost, execReportUrl, get, type ExecJob, type ExecJobDetail, type ExecRun, type Finding, type TaskVerdictDetail } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import OperatorToken from "@/components/OperatorToken";
import { Btn, ConfidenceTag, Empty, ErrorBanner, PageHeader, Panel, Status, VerdictBadge, fmt } from "@/components/ui";

const ACTIVE = (s?: string) => s === "queued" || s === "running";
const OUT_COLOR: Record<string, string> = {
  passed: "bg-emerald-500", tests_failed: "bg-red-500", timeout: "bg-orange-400", oom: "bg-orange-500", verifier_error: "bg-amber-400", no_tests: "bg-amber-300",
  infra_error: "bg-violet-500", harness_error: "bg-violet-400", config_error: "bg-violet-400", killed: "bg-violet-400", cancelled: "bg-zinc-600",
};
const OUT_HELP: Record<string, string> = {
  passed: "all tests passed", tests_failed: "one or more tests failed", timeout: "exceeded the time limit", oom: "killed for exceeding the memory limit",
  verifier_error: "tests could not be collected / errored", no_tests: "no tests ran", infra_error: "environment failure (not a verdict about the package)",
  harness_error: "sandbox harness failure (environment)", config_error: "configuration/integrity error (environment)", killed: "killed by the environment", cancelled: "cancelled",
};
const dot = (j?: ExecJob) => (j?.outcome ? OUT_COLOR[j.outcome] ?? "bg-zinc-500" : j?.status === "running" ? "bg-sky-400 animate-pulse" : "bg-zinc-700");
const subject = (j: ExecJob) => (j.control_id ? `control · ${j.control_id}` : "oracle");
const ms = (n: number | null | undefined) => (n == null ? "—" : n < 1000 ? `${n} ms` : `${(n / 1000).toFixed(2)} s`);

function Timeline({ jobs, selected, onPick }: { jobs: ExecJob[]; selected: string | null; onPick: (id: string) => void }) {
  const t = jobs.filter((j) => j.started_at);
  if (!t.length) return <Empty>No job has started yet.</Empty>;
  const start = Math.min(...t.map((j) => +new Date(j.started_at!)));
  const end = Math.max(...t.map((j) => +new Date(j.finished_at ?? new Date().toISOString())), start + 1);
  const span = end - start;
  const rows = [...new Set(t.map((j) => `${j.task_slug}|${subject(j)}`))];
  return (
    <div className="space-y-1 p-4" role="group" aria-label="Execution timeline">
      <div className="mb-2 flex justify-between font-mono text-[11px] text-muted"><span>0</span><span>{(span / 1000).toFixed(1)} s wall clock</span></div>
      {rows.map((row) => {
        const [task, subj] = row.split("|");
        return (
          <div key={row} className="flex items-center gap-3">
            <div className="w-40 shrink-0 truncate text-xs" title={row}><span className="text-muted">{task}</span> {subj}</div>
            <div className="relative h-5 flex-1 rounded bg-line/50">
              {t.filter((j) => `${j.task_slug}|${subject(j)}` === row).map((j) => {
                const s = +new Date(j.started_at!), e = +new Date(j.finished_at ?? new Date().toISOString());
                return (
                  <button key={j.id} onClick={() => onPick(j.id)} aria-label={`${row} repeat ${j.repeat_index}: ${j.outcome ?? j.status}`}
                    title={`repeat ${j.repeat_index} · ${j.outcome ?? j.status} · ${ms(j.duration_ms)}`}
                    className={`absolute top-0.5 h-4 min-w-[5px] rounded-sm opacity-90 transition-all hover:opacity-100 ${dot(j)} ${selected === j.id ? "ring-2 ring-white" : ""}`}
                    style={{ left: `${((s - start) / span) * 100}%`, width: `${Math.max(((e - s) / span) * 100, 0.8)}%` }} />
                );
              })}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function Matrix({ run, jobs, selected, onPick }: { run: ExecRun; jobs: ExecJob[]; selected: string | null; onPick: (id: string) => void }) {
  const tasks = Object.keys(run.config.tasks);
  return (
    <div className="divide-y divide-line">
      {tasks.map((slug) => {
        const det: TaskVerdictDetail | undefined = run.summary.tasks?.[slug];
        const problems = run.config.tasks[slug].problems;
        const subjects = ["", ...run.config.tasks[slug].controls];
        return (
          <div key={slug} className="p-4">
            <div className="mb-2 flex items-center gap-3"><span className="font-medium">{slug}</span>{det && <VerdictBadge value={det.verdict} />}
              <span className="text-xs text-muted">limits {run.config.tasks[slug].limits.timeout_s}s · {run.config.tasks[slug].limits.memory_mb} MB · {run.config.tasks[slug].limits.cpus} cpu</span></div>
            {problems.length > 0 && <ul className="mb-2 list-disc pl-5 text-xs text-violet-300">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
            {problems.length === 0 && (
              <div className="overflow-x-auto"><table className="w-full min-w-[34rem] text-xs">
                <thead><tr className="text-left text-muted"><th className="py-1 pr-3 font-medium">Subject</th><th className="py-1 pr-3 font-medium">Expected</th><th className="py-1 pr-3 font-medium">Repeats</th><th className="py-1 pr-3 font-medium">Observed</th><th className="py-1 font-medium">Reproducible</th></tr></thead>
                <tbody>
                  {subjects.map((cid) => {
                    const js = jobs.filter((j) => j.task_slug === slug && j.control_id === cid).sort((a, b) => a.repeat_index - b.repeat_index);
                    const digests = new Set(js.map((j) => j.result_digest).filter(Boolean));
                    const cs = cid ? det?.controls?.[cid] : undefined;
                    const done = js.length > 0 && js.every((j) => j.outcome);
                    return (
                      <tr key={cid} className="border-t border-line/60">
                        <td className="py-1.5 pr-3 font-mono">{cid ? `control · ${cid}` : "oracle (reference)"}</td>
                        <td className="py-1.5 pr-3 text-muted">{cid ? "must fail the right tests" : "must pass"}</td>
                        <td className="py-1.5 pr-3"><span className="flex gap-1">{js.map((j) => (
                          <button key={j.id} onClick={() => onPick(j.id)} aria-label={`${slug} ${subject(j)} repeat ${j.repeat_index}: ${j.outcome ?? j.status}`} title={`repeat ${j.repeat_index}: ${j.outcome ?? j.status} — ${OUT_HELP[j.outcome ?? ""] ?? ""}`}
                            className={`h-3.5 w-3.5 rounded-full ${dot(j)} ${selected === j.id ? "ring-2 ring-white ring-offset-1 ring-offset-panel" : ""}`} />))}</span></td>
                        <td className="py-1.5 pr-3 font-mono">{cs ? <span className={cs.state === "rejected" ? "text-emerald-300" : "text-amber-300"}>{cs.state}</span> : done ? <Status value={js[0].outcome ?? ""} /> : "…"}</td>
                        <td className="py-1.5 font-mono">{done ? (digests.size <= 1 ? <span className="text-emerald-300" title={[...digests][0] ?? ""}>✓ identical · {[...digests][0]?.slice(0, 8)}</span> : <span className="text-red-300">✗ {digests.size} distinct results</span>) : "…"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table></div>
            )}
          </div>
        );
      })}
    </div>
  );
}

const TCOL: Record<string, string> = { passed: "text-emerald-300", failed: "text-red-300", error: "text-amber-300", skipped: "text-zinc-400", xfailed: "text-zinc-400", xpassed: "text-amber-300" };
function JobInspector({ jobId }: { jobId: string | null }) {
  const { data: j, error } = useApi(() => (jobId ? get<ExecJobDetail>(`/api/v1/execution/jobs/${jobId}`) : Promise.resolve(null)), (d) => (d && (d.status === "running" || d.status === "queued") ? 1500 : 0), [jobId]);
  const [filter, setFilter] = useState<string>("all");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const tests = useMemo(() => (j?.tests ?? []).filter((t) => (filter === "all" || t.outcome === filter) && (!q || t.nodeid.toLowerCase().includes(q.toLowerCase()))), [j, filter, q]);
  if (!jobId) return <Panel title="Job inspector"><Empty>Select a job from the timeline or the comparison matrix.</Empty></Panel>;
  if (error) return <Panel title="Job inspector"><Empty>{error}</Empty></Panel>;
  if (!j) return <Panel title="Job inspector"><Empty>Loading…</Empty></Panel>;
  const sum = j.summary;
  const counts: [string, number][] = [["all", j.tests.length], ["passed", sum.passed ?? 0], ["failed", sum.failed ?? 0], ["skipped", sum.skipped ?? 0], ["error", sum.error ?? 0]];
  const h = j.sandbox?.hardening as Record<string, unknown> | undefined;
  return (
    <Panel title={`Job inspector — ${j.task_slug} · ${subject(j)} · repeat ${j.repeat_index}`}>
      <div className="grid gap-px bg-line lg:grid-cols-3">
        <div className="space-y-2 bg-panel p-4 lg:col-span-2">
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <Status value={j.outcome ?? j.status} /><span className="text-muted">{OUT_HELP[j.outcome ?? ""] ?? ""}</span>
          </div>
          {j.error && <p role="alert" className="rounded border border-violet-900/60 bg-violet-950/30 px-3 py-2 text-xs text-violet-200">{j.error}</p>}
          {(sum.collection_errors?.length ?? 0) > 0 && <div className="rounded border border-amber-900/60 bg-amber-950/20 p-3 text-xs"><div className="mb-1 font-medium text-amber-300">Collection errors</div>
            {sum.collection_errors!.map((c, i) => <pre key={i} className="overflow-x-auto whitespace-pre-wrap font-mono text-[11px] text-amber-100">{c.message}</pre>)}</div>}
          <div className="flex flex-wrap items-center gap-2" role="toolbar" aria-label="Test filters">
            {counts.map(([k, n]) => (
              <button key={k} onClick={() => setFilter(k)} aria-pressed={filter === k}
                className={`rounded border px-2 py-0.5 text-xs ${filter === k ? "border-accent bg-line text-fg" : "border-line text-muted hover:text-fg"}`}>{k} <span className="font-mono">{n}</span></button>))}
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search tests…" aria-label="Search tests" className="ml-auto w-44 rounded border border-line bg-bg px-2 py-1 text-xs outline-none focus:border-accent" />
          </div>
          {j.tests.length === 0 ? <Empty>No test results were produced{j.outcome && j.outcome !== "passed" ? ` (${j.outcome})` : ""}.</Empty> : (
            <ul className="divide-y divide-line rounded border border-line" aria-label="Test results">
              {tests.map((t) => {
                const k = t.nodeid; const exp = open[k];
                return (
                  <li key={k}>
                    <button onClick={() => setOpen((o) => ({ ...o, [k]: !o[k] }))} aria-expanded={!!exp} className="flex w-full items-start gap-3 px-3 py-1.5 text-left hover:bg-line/40">
                      <span className={`w-14 shrink-0 font-mono text-xs ${TCOL[t.outcome] ?? ""}`}>{t.outcome}</span>
                      <span className="min-w-0 flex-1 break-all font-mono text-xs">{t.nodeid}</span>
                      <span className="font-mono text-[11px] text-muted">{(t.duration_s * 1000).toFixed(0)} ms</span>
                    </button>
                    {exp && <div className="space-y-1 border-t border-line bg-bg px-3 py-2">
                      <div className="text-[11px] text-muted">failure evidence · phase {t.phase}</div>
                      <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-[11px]">{t.message || "(no message)"}</pre>
                      {t.detail && <pre className="max-h-64 overflow-auto whitespace-pre-wrap font-mono text-[11px] text-muted">{t.detail}</pre>}
                    </div>}
                  </li>
                );
              })}
              {tests.length === 0 && <li className="px-3 py-3 text-xs text-muted">No tests match.</li>}
            </ul>
          )}
          {(["stdout_tail", "stderr_tail"] as const).map((k) => (
            <details key={k} className="rounded border border-line"><summary className="cursor-pointer px-3 py-1.5 text-xs text-muted hover:text-fg">{k === "stdout_tail" ? "stdout" : "stderr"} ({(j[k] ?? "").length} chars{(k === "stdout_tail" ? sum.stdout_truncated : sum.stderr_truncated) ? ", truncated to tail" : ""})</summary>
              <pre className="max-h-72 overflow-auto whitespace-pre-wrap border-t border-line bg-bg p-3 font-mono text-[11px]">{j[k] || "(empty)"}</pre></details>))}
        </div>
        <div className="space-y-3 bg-panel p-4 text-xs">
          <div className="font-medium uppercase tracking-wider text-muted">Measurements</div>
          <dl className="grid grid-cols-2 gap-y-1">
            <dt className="text-muted">Duration</dt><dd className="font-mono">{ms(j.duration_ms)}</dd>
            <dt className="text-muted">Exit code</dt><dd className="font-mono">{j.exit_code ?? "—"}</dd>
            <dt className="text-muted">Attempts</dt><dd className="font-mono">{j.attempts}</dd>
            <dt className="text-muted" title={j.sandbox?.peak_rss_source}>Peak RSS</dt><dd className="font-mono">{j.sandbox?.peak_rss_mb != null ? `${j.sandbox.peak_rss_mb} MB` : "—"}{j.sandbox?.limits ? ` / ${j.sandbox.limits.memory_mb} MB` : ""}</dd>
            <dt className="text-muted">OOM killed</dt><dd className="font-mono">{String(j.oom_killed)}</dd>
            <dt className="text-muted">Timed out</dt><dd className="font-mono">{String(j.timed_out)}</dd>
            <dt className="text-muted">Worker</dt><dd className="truncate font-mono" title={j.worker ?? ""}>{j.worker ?? "—"}</dd>
            <dt className="text-muted">Container</dt><dd className="truncate font-mono" title={j.container_id ?? ""}>{j.container_id?.slice(0, 12) ?? "—"}</dd>
            <dt className="text-muted">Result digest</dt><dd className="truncate font-mono" title={j.result_digest ?? ""}>{j.result_digest?.slice(0, 12) ?? "—"}</dd>
          </dl>
          <p className="text-[11px] text-muted">Peak RSS is measured inside the container with getrusage(RUSAGE_CHILDREN) for the test process. CPU time is not shown as a limit utilisation.</p>
          <div className="font-medium uppercase tracking-wider text-muted">Sandbox, as applied by the daemon</div>
          {h ? (
            <ul className="space-y-1 font-mono text-[11px]">
              <li>network: <b>{String(h.network_mode)}</b></li><li>rootfs read-only: <b>{String(h.readonly_rootfs)}</b></li><li>privileged: <b>{String(h.privileged)}</b></li>
              <li>cap_drop: <b>{JSON.stringify(h.cap_drop)}</b></li><li>security: <b>{JSON.stringify(h.security_opt)}</b></li><li>user: <b>{String(h.user)}</b></li>
              <li>pids limit: <b>{String(h.pids_limit)}</b></li><li>memory: <b>{h.memory_bytes ? `${Number(h.memory_bytes) / 1048576} MB` : "—"}</b> (swap = memory)</li>
              <li>tmpfs: <b>{JSON.stringify(h.tmpfs)}</b></li><li>host mounts / binds: <b>{h.binds || h.mounts ? "PRESENT" : "none"}</b></li>
            </ul>
          ) : <p className="text-muted">Not recorded (job never reached a container).</p>}
        </div>
      </div>
    </Panel>
  );
}

export default function ExecutionRunPage() {
  const { id } = useParams<{ id: string }>();
  const { data: run, error, reload } = useApi(() => get<ExecRun>(`/api/v1/execution/runs/${id}`), (d) => (ACTIVE(d?.status) ? 1000 : 0), [id]);
  const jobs = useApi(() => get<ExecJob[]>(`/api/v1/execution/runs/${id}/jobs`), () => (ACTIVE(run?.status) || !run ? 1000 : 0), [id, run?.status]);
  const findings = useApi(() => (run?.status === "completed" ? get<Finding[]>(`/api/v1/execution/runs/${id}/findings`) : Promise.resolve([] as Finding[])), 0, [id, run?.status]);
  const [selected, setSelected] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [, setTok] = useState(false);
  if (error && !run) return <ErrorBanner error={error} />;
  if (!run) return <p className="p-8 text-muted">Loading…</p>;
  const list = jobs.data ?? [];
  const pct = run.progress_total ? Math.round((run.progress_done / run.progress_total) * 100) : 0;
  async function act(path: string) {
    setMsg(null);
    try { await execPost(`/runs/${id}${path}`); await reload(); await jobs.reload(); }
    catch (e) { setMsg(e instanceof ApiError && e.status === 401 ? "Operator token missing or wrong." : (e as Error).message); }
  }
  const v = run.summary.verdict;
  return (
    <>
      <PageHeader title={<>{run.benchmark_name} <span className="font-mono text-muted">@ {run.version_label}</span></>}
        sub={<>Runtime validation <span className="font-mono">{run.id.slice(0, 8)}</span> · <Link className="hover:text-accent" href={`/benchmarks/${run.benchmark_id}`}>benchmark</Link> · <Link className="hover:text-accent" href="/executions">all executions</Link></>}>
        <div className="flex flex-wrap items-center gap-2">
          {ACTIVE(run.status) && <><Btn onClick={() => act("/requeue")} title="Re-dispatch stuck jobs">Requeue</Btn><Btn onClick={() => act("/cancel")}>Cancel</Btn></>}
          {run.status === "completed" && <Btn href={execReportUrl(run.id)}>Download report</Btn>}
        </div>
      </PageHeader>
      <div className="space-y-4 p-4 md:p-8">
        {msg && <p role="alert" className="text-xs text-red-300">{msg}</p>}
        {ACTIVE(run.status) && <div className="flex justify-end"><OperatorToken onChange={setTok} /></div>}
        <div className="grid gap-4 md:grid-cols-2">
          <Panel title="Runtime validation (sandboxed execution)">
            <div className="space-y-3 p-4">
              <div className="flex items-center gap-4"><VerdictBadge value={run.verdict} size="lg" /><Status value={run.status} /></div>
              {v ? <><p>{v.explanation}</p><p className="text-xs text-muted">{v.disclaimer}</p></> : ACTIVE(run.status) ? <p className="text-muted">Running {run.progress_done}/{run.progress_total} jobs…</p> : null}
              <div><div className="h-1 rounded bg-line"><div className={`h-1 rounded transition-all ${run.status === "completed" ? "bg-emerald-500" : "bg-sky-400"}`} style={{ width: `${run.status === "completed" ? 100 : pct}%` }} /></div></div>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
                <dt className="text-muted">Created</dt><dd>{fmt(run.created_at)}</dd><dt className="text-muted">Started</dt><dd>{fmt(run.started_at)}</dd><dt className="text-muted">Finished</dt><dd>{fmt(run.finished_at)}</dd>
                <dt className="text-muted">Repeats</dt><dd className="font-mono">{run.config.repeats}</dd><dt className="text-muted">Runtime image</dt><dd className="font-mono">{run.config.runtime_image}</dd>
                <dt className="text-muted">Jobs</dt><dd className="font-mono">{run.progress_done}/{run.progress_total}</dd>
              </dl>
            </div>
          </Panel>
          <Panel title="Static QC (no code executed)">
            <div className="space-y-3 p-4">
              <div className="flex items-center gap-4"><VerdictBadge value={run.static_verdict} size="lg" />{!run.static_verdict && <span className="text-muted">not yet run for this version</span>}</div>
              <p className="text-xs text-muted">Static QC inspects files without running them. Its verdict and the runtime verdict answer different questions and are never merged: a GO says the package is well-formed; a runtime PASS says the reference solution and its tests agree and wrong solutions are rejected.</p>
              {run.version_id && <Link className="text-xs text-accent hover:underline" href={`/benchmarks/${run.benchmark_id}`}>Open QC results →</Link>}
            </div>
          </Panel>
        </div>
        <Panel title="Execution timeline" action={<span className="text-xs text-muted">click a bar to inspect</span>}><Timeline jobs={list} selected={selected} onPick={setSelected} /></Panel>
        <Panel title="Oracle vs negative controls · reproducibility"><Matrix run={run} jobs={list} selected={selected} onPick={setSelected} /></Panel>
        <Panel title="Outcome legend"><div className="flex flex-wrap gap-x-4 gap-y-1 p-4 text-xs">{Object.entries(OUT_HELP).map(([k, h]) => <span key={k} className="flex items-center gap-1.5" title={h}><span className={`h-2.5 w-2.5 rounded-full ${OUT_COLOR[k]}`} />{k}</span>)}</div></Panel>
        <JobInspector jobId={selected} />
        <Panel title={`Runtime findings (${findings.data?.length ?? 0})`}>
          {run.status !== "completed" ? <Empty>Findings are produced when the run completes.</Empty> : (findings.data ?? []).length === 0 ? <Empty>No runtime findings.</Empty> : (
            <ul className="divide-y divide-line">
              {findings.data!.map((f) => (
                <li key={f.id} className="space-y-1 px-4 py-3">
                  <div className="flex flex-wrap items-center gap-2"><Status value={f.severity} /><span className="font-mono text-xs text-accent">{f.rule_id}</span><span className="font-medium">{f.title}</span><ConfidenceTag value={f.confidence} />
                    {f.task_slug && <span className="font-mono text-xs text-muted">task {f.task_slug}</span>}<span className="rounded border border-line px-1.5 text-[11px] text-muted">{f.category}</span></div>
                  <p>{f.message}</p><p className="text-xs text-muted">Remediation: {f.remediation}</p>
                  <details><summary className="cursor-pointer text-xs text-muted hover:text-fg">evidence</summary><pre className="overflow-x-auto rounded bg-bg p-2 font-mono text-[11px]">{JSON.stringify(f.evidence, null, 2)}</pre></details>
                </li>))}
            </ul>)}
        </Panel>
      </div>
    </>
  );
}
