import type { ReactNode } from "react";

export function PageHeader({ title, sub, children }: { title: string; sub?: string; children?: ReactNode }) {
  return (
    <div className="flex items-end justify-between border-b border-line px-8 py-5">
      <div>
        <h1 className="text-lg font-semibold tracking-tight">{title}</h1>
        {sub && <p className="mt-0.5 text-muted">{sub}</p>}
      </div>
      {children}
    </div>
  );
}

export function Panel({ title, children, className = "" }: { title?: string; children: ReactNode; className?: string }) {
  return (
    <section className={`rise rounded-md border border-line bg-panel ${className}`}>
      {title && <h2 className="border-b border-line px-4 py-2.5 text-xs font-medium uppercase tracking-wider text-muted">{title}</h2>}
      {children}
    </section>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="px-4 py-8 text-center text-muted">{children}</p>;
}

export function ErrorBanner({ error }: { error: string }) {
  return (
    <div className="m-8 rounded-md border border-red-900/60 bg-red-950/30 px-4 py-3 text-red-300">
      Cannot reach the backend ({error}). Is the API running?
    </div>
  );
}

const TONE: Record<string, string> = {
  ok: "bg-emerald-400", queued: "bg-zinc-400", running: "bg-sky-400", succeeded: "bg-emerald-400",
  failed: "bg-red-400", cancelled: "bg-zinc-600", degraded: "bg-amber-400",
  critical: "bg-red-500", high: "bg-orange-400", medium: "bg-amber-400", low: "bg-sky-400", info: "bg-zinc-400",
};

export function Status({ value }: { value: string }) {
  const tone = TONE[value] ?? (value.startsWith("error") ? "bg-red-400" : "bg-zinc-500");
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`h-1.5 w-1.5 rounded-full ${tone}`} />
      <span className="font-mono text-xs">{value}</span>
    </span>
  );
}

export function BarList({ items, empty }: { items: { key: string; count: number }[]; empty: string }) {
  const max = Math.max(1, ...items.map((i) => i.count));
  if (!items.length) return <Empty>{empty}</Empty>;
  return (
    <ul className="space-y-2.5 p-4">
      {items.map((i) => (
        <li key={i.key}>
          <div className="mb-1 flex justify-between"><Status value={i.key} /><span className="font-mono text-xs text-muted">{i.count}</span></div>
          <div className="h-1 rounded bg-line"><div className="grow h-1 rounded bg-accent" style={{ width: `${(i.count / max) * 100}%` }} /></div>
        </li>
      ))}
    </ul>
  );
}

export const Th = ({ children }: { children: ReactNode }) => (
  <th className="px-4 py-2 text-left text-xs font-medium text-muted">{children}</th>
);
export const Td = ({ children, mono }: { children: ReactNode; mono?: boolean }) => (
  <td className={`px-4 py-2 ${mono ? "font-mono text-xs" : ""}`}>{children}</td>
);
export const fmt = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "—");
