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
    <section className={`rise rounded-md border border-line bg-panel ${className}`}>
      {title && (
        <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
          <h2 className="text-xs font-medium uppercase tracking-wider text-muted">{title}</h2>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="px-4 py-8 text-center text-muted">{children}</p>;
}

export function ErrorBanner({ error }: { error: string }) {
  return (
    <div role="alert" className="m-4 rounded-md border border-red-900/60 bg-red-950/30 px-4 py-3 text-red-300 md:m-8">
      Cannot reach the backend ({error}). Is the API running?
    </div>
  );
}

const TONE: Record<string, string> = {
  ok: "bg-emerald-400", queued: "bg-zinc-400", running: "bg-sky-400 animate-pulse", completed: "bg-emerald-400",
  failed: "bg-red-400", cancelled: "bg-zinc-600", degraded: "bg-amber-400",
  critical: "bg-red-500", high: "bg-orange-400", medium: "bg-amber-400", low: "bg-sky-400", info: "bg-zinc-500",
  passed: "bg-emerald-400", tests_failed: "bg-red-400", timeout: "bg-orange-400", oom: "bg-orange-400", verifier_error: "bg-amber-400",
  no_tests: "bg-amber-400", infra_error: "bg-violet-400", harness_error: "bg-violet-400", config_error: "bg-violet-400", killed: "bg-violet-400",
};

export function Status({ value }: { value: string }) {
  const tone = TONE[value] ?? (value.startsWith("error") ? "bg-red-400" : "bg-zinc-500");
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`h-1.5 w-1.5 rounded-full ${tone}`} aria-hidden />
      <span className="font-mono text-xs">{value}</span>
    </span>
  );
}

const VERDICT: Record<string, string> = {
  GO: "border-emerald-700/60 bg-emerald-950/40 text-emerald-300",
  "NO-GO": "border-red-700/60 bg-red-950/40 text-red-300",
  PASS: "border-emerald-700/60 bg-emerald-950/40 text-emerald-300",
  FAIL: "border-red-700/60 bg-red-950/40 text-red-300",
  INCONCLUSIVE: "border-violet-700/60 bg-violet-950/40 text-violet-300",
  REVIEW: "border-amber-700/60 bg-amber-950/40 text-amber-300",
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
  critical: "bg-red-500", high: "bg-orange-400", medium: "bg-amber-400", low: "bg-sky-400", info: "bg-zinc-500",
};

export function ConfidenceTag({ value }: { value: string }) {
  return value === "confirmed" ? (
    <span title="Objectively present condition" className="rounded border border-line px-1.5 py-0.5 text-[11px] text-fg">confirmed</span>
  ) : (
    <span title="Pattern-based warning; may be a false positive" className="rounded border border-dashed border-zinc-600 px-1.5 py-0.5 text-[11px] text-muted">heuristic</span>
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
    variant === "primary" ? "bg-accent text-black hover:opacity-90" : "border border-line text-fg hover:bg-line/60"}`;
  return href ? <a href={href} className={cls} title={title}>{children}</a> : (
    <button onClick={onClick} disabled={disabled} className={cls} title={title}>{children}</button>
  );
}
