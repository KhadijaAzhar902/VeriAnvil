"use client";
import { useRef, useState } from "react";
import { DEMO } from "@/lib/demo";
import { ApiError, uploadPackage, type UploadResult, type Violation } from "@/lib/api";

const MAX_BYTES = 25 * 1024 * 1024; // mirrors backend default; the server remains the authority

type State =
  | { kind: "idle" }
  | { kind: "uploading"; name: string; pct: number }
  | { kind: "ok"; result: UploadResult }
  | { kind: "error"; name: string; message: string; violations: Violation[] };

function LiveUploadZone({ onDone }: { onDone: (r: UploadResult) => void }) {
  const [state, setState] = useState<State>({ kind: "idle" });
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  async function send(file: File) {
    if (!file.name.toLowerCase().endsWith(".zip")) {
      return setState({ kind: "error", name: file.name, message: "Only .zip packages are accepted", violations: [{ code: "CLIENT_NOT_ZIP", message: "File extension must be .zip", path: null }] });
    }
    if (file.size > MAX_BYTES) {
      return setState({ kind: "error", name: file.name, message: "File too large", violations: [{ code: "ARC_TOO_LARGE", message: `${(file.size / 1048576).toFixed(1)} MiB exceeds the 25 MiB limit`, path: null }] });
    }
    setState({ kind: "uploading", name: file.name, pct: 0 });
    try {
      const result = await uploadPackage(file, (pct) => setState({ kind: "uploading", name: file.name, pct }));
      setState({ kind: "ok", result });
      onDone(result);
    } catch (e) {
      const err = e as ApiError;
      setState({ kind: "error", name: file.name, message: err.message, violations: err.violations ?? [] });
    }
  }

  return (
    <div>
      <div
        role="button" tabIndex={0} aria-label="Upload benchmark package: drop a .zip here or press Enter to browse"
        onClick={() => input.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files?.[0]; if (f) send(f); }}
        className={`cursor-pointer rounded-md border border-dashed px-6 py-8 text-center transition-colors focus:outline-none focus-visible:border-accent ${over ? "border-accent bg-accent/5" : "border-line bg-panel hover:border-neutral/40"}`}
      >
        <input ref={input} type="file" accept=".zip,application/zip" hidden
          onChange={(e) => { const f = e.target.files?.[0]; if (f) send(f); e.target.value = ""; }} />
        <p className="font-medium">{over ? "Release to upload" : "Drop a benchmark package (.zip) here"}</p>
        <p className="mt-1 text-xs text-muted">or click to browse · validated server-side (path, symlink, size, ratio, duplicate checks) · never executed</p>
      </div>

      {state.kind === "uploading" && (
        <div className="mt-3 rise" aria-live="polite">
          <div className="mb-1 flex justify-between text-xs"><span className="font-mono">{state.name}</span><span className="font-mono text-muted">{state.pct < 100 ? `${state.pct}%` : "validating…"}</span></div>
          <div className="h-1 rounded bg-line"><div className="h-1 rounded bg-accent transition-all" style={{ width: `${state.pct}%` }} /></div>
        </div>
      )}
      {state.kind === "ok" && (
        <div className="rise mt-3 rounded-md border border-ok/40 bg-ok/10 px-4 py-3" role="status">
          <p className="text-ok">
            {state.result.deduplicated ? "Identical package already ingested — " : "Accepted — "}
            <span className="font-mono">{state.result.benchmark.slug}@{state.result.version.version}</span>
            <span className="text-muted"> · sha256 {state.result.version.sha256.slice(0, 12)}… · {state.result.version.file_count} files · {state.result.version.task_count} tasks</span>
          </p>
          {state.result.run && (
            <p className="mt-1 text-xs text-muted">
              QC run {state.result.run.status}
              {state.result.run.status === "queued" && !state.result.enqueued ? " — the job queue is unreachable, so it was not dispatched; open the run to retry" : ""}.
              {" "}<a className="text-accent hover:underline" href={`/runs/${state.result.run.id}`}>Open run</a>
            </p>
          )}
        </div>
      )}
      {state.kind === "error" && (
        <div className="rise mt-3 rounded-md border border-danger/40 bg-danger/10 px-4 py-3" role="alert">
          <p className="font-medium text-danger">Rejected: <span className="font-mono text-xs">{state.name}</span></p>
          {state.violations.length ? (
            <ul className="mt-2 space-y-1">
              {state.violations.map((v, i) => (
                <li key={i} className="flex gap-2 text-xs"><span className="shrink-0 font-mono text-danger">{v.code}</span><span>{v.message}{v.path && <span className="font-mono text-muted"> — {v.path}</span>}</span></li>
              ))}
            </ul>
          ) : <p className="mt-1 text-xs">{state.message}</p>}
        </div>
      )}
    </div>
  );
}

export default function UploadZone(props: { onDone: (r: UploadResult) => void }) {
  if (DEMO) return <p className="rounded-md border border-dashed border-line p-4 text-sm text-muted">Uploading is disabled in the public demo. Run the platform locally to check your own packages.</p>;
  return <LiveUploadZone {...props} />;
}
