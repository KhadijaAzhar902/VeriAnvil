import type { ReactNode } from "react";

export function PageHeader({ title, sub, children }: { title: ReactNode; sub?: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex flex-col gap-3 border-b border-line px-4 py-5 sm:flex-row sm:items-end sm:justify-between md:px-8">
      <div className="min-w-0">
        <h1 className="truncate text-lg font-semibold tracking-tight">{title}</h1>
        {sub && <p className="mt-0.5 text-muted">{sub}</p>}
      </div>
      {children}
    </div>
  );
}

export function Panel({ title, children, className = "", action }: { title?: string; children: ReactNode; className?: string; action?: ReactNode }) {
  return (
    <section className={`rounded-lg border border-line bg-panel ${className}`}>
      {title && (
        <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
          <h2 className="text-[13px] font-medium text-fg">{title}</h2>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div role="status" aria-label="Loading" className="space-y-2 p-4">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton h-4 rounded" />)}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  if (children === "Loading…") return <Skeleton />;
  return <p className="px-4 py-8 text-center text-muted">{children}</p>;
}

export function ErrorBanner({ error }: { error: string }) {
  return (
    <div role="alert" className="m-4 rounded-md border border-danger/40 bg-danger/10 px-4 py-3 text-danger md:m-8">
      <strong className="font-medium">Cannot reach the backend.</strong> {error}. Check that the API is running.
    </div>
  );
}

const TONE: Record<string, string> = {
  ok: "bg-ok", queued: "bg-neutral", running: "bg-info animate-pulse", completed: "bg-ok",
  failed: "bg-danger", cancelled: "bg-neutral", degraded: "bg-warn",
  critical: "bg-danger", high: "bg-severe", medium: "bg-warn", low: "bg-info", info: "bg-neutral",
  passed: "bg-ok", tests_failed: "bg-danger", timeout: "bg-severe", oom: "bg-severe", verifier_error: "bg-warn",
  no_tests: "bg-warn", infra_error: "bg-special", harness_error: "bg-special", config_error: "bg-special", killed: "bg-special",
};

export function Status({ value }: { value: string }) {
  const tone = TONE[value] ?? (value.startsWith("error") ? "bg-danger" : "bg-neutral");
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`h-1.5 w-1.5 rounded-full ${tone}`} aria-hidden />
      <span className="font-mono text-xs">{value}</span>
    </span>
  );
}

const VERDICT: Record<string, string> = {
  GO: "border-ok/40 bg-ok/10 text-ok",
  "NO-GO": "border-danger/40 bg-danger/10 text-danger",
  PASS: "border-ok/40 bg-ok/10 text-ok",
  FAIL: "border-danger/40 bg-danger/10 text-danger",
  INCONCLUSIVE: "border-special/40 bg-special/10 text-special",
  REVIEW: "border-warn/40 bg-warn/10 text-warn",
};
export function VerdictBadge({ value, size = "sm" }: { value: string | null | undefined; size?: "sm" | "lg" }) {
  if (!value) return <span className="font-mono text-xs text-muted">—</span>;
  return (
    <span className={`inline-block rounded border font-mono font-semibold ${VERDICT[value] ?? ""} ${size === "lg" ? "px-3 py-1 text-xl" : "px-1.5 py-0.5 text-xs"}`}>
      {value}
    </span>
  );
}

export const SEV_ORDER = ["critical", "high", "medium", "low", "info"];
export const SEV_BAR: Record<string, string> = {
  critical: "bg-danger", high: "bg-severe", medium: "bg-warn", low: "bg-info", info: "bg-neutral",
};

export function ConfidenceTag({ value }: { value: string }) {
  return value === "confirmed" ? (
    <span title="Objectively present condition" className="rounded border border-line px-1.5 py-0.5 text-[11px] text-fg">confirmed</span>
  ) : (
    <span title="Pattern-based warning; may be a false positive" className="rounded border border-dashed border-neutral/40 px-1.5 py-0.5 text-[11px] text-muted">heuristic</span>
  );
}

export function BarList({ items, empty, onPick, active }: {
  items: { key: string; count: number }[]; empty: string; onPick?: (k: string) => void; active?: string[];
}) {
  const max = Math.max(1, ...items.map((i) => i.count));
  if (!items.length) return <Empty>{empty}</Empty>;
  return (
    <ul className="space-y-2.5 p-4">
      {items.map((i) => {
        const inner = (
          <>
            <div className="mb-1 flex justify-between"><Status value={i.key} /><span className="font-mono text-xs text-muted">{i.count}</span></div>
            <div className="h-1 rounded bg-line"><div className={`grow h-1 rounded ${SEV_BAR[i.key] ?? "bg-accent"}`} style={{ width: `${(i.count / max) * 100}%` }} /></div>
          </>
        );
        return (
          <li key={i.key}>
            {onPick ? (
              <button onClick={() => onPick(i.key)} aria-pressed={active?.includes(i.key)}
                className={`block w-full rounded px-1 py-0.5 text-left transition-colors hover:bg-line/60 ${active?.includes(i.key) ? "bg-line" : ""}`}>{inner}</button>
            ) : inner}
          </li>
        );
      })}
    </ul>
  );
}

export const Th = ({ children, className = "" }: { children?: ReactNode; className?: string }) => (
  <th className={`px-4 py-2 text-left text-xs font-medium text-muted ${className}`}>{children}</th>
);
export const Td = ({ children, mono, className = "" }: { children?: ReactNode; mono?: boolean; className?: string }) => (
  <td className={`px-4 py-2 ${mono ? "font-mono text-xs" : ""} ${className}`}>{children}</td>
);
export const fmt = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "—");
export const bytes = (n: number) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KiB` : `${(n / 1048576).toFixed(1)} MiB`);

export function Btn({ children, onClick, href, variant = "ghost", disabled, title }: {
  children: ReactNode; onClick?: () => void; href?: string; variant?: "primary" | "ghost"; disabled?: boolean; title?: string;
}) {
  const cls = `inline-flex items-center gap-1.5 rounded px-3 py-1.5 font-medium transition-opacity disabled:opacity-40 ${
    variant === "primary" ? "bg-accent text-accent-fg hover:opacity-90" : "border border-line text-fg hover:bg-line/60"}`;
  return href ? <a href={href} className={cls} title={title}>{children}</a> : (
    <button onClick={onClick} disabled={disabled} className={cls} title={title}>{children}</button>
  );
}
