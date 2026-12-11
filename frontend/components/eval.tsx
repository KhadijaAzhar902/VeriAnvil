"use client";
import type { ReactNode } from "react";
import { CATEGORY_LABEL } from "@/lib/api";

export const CAT_COLOR: Record<string, string> = {
  passed: "#34d399", assertion_failure: "#fbbf24", implementation_failure: "#f87171", instruction_following: "#fb923c", invalid_format: "#c084fc",
  benchmark_defect: "#f472b6", provider_error: "#60a5fa", infrastructure_error: "#818cf8", timeout: "#22d3ee", resource_limit: "#b91c1c", inconclusive: "#a1a1aa",
};

export function MockBadge({ title = "Simulated by the deterministic mock provider — not a real model result" }: { title?: string }) {
  return <span title={title} className="inline-block rounded border border-dashed border-amber-600/70 bg-amber-950/30 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-amber-300">mock</span>;
}

export function MockBanner({ children }: { children?: ReactNode }) {
  return (
    <div role="note" className="mx-4 mt-4 rounded-md border border-dashed border-amber-700/60 bg-amber-950/20 px-4 py-2 text-xs text-amber-200 md:mx-8">
      <strong>Mock-provider results.</strong> {children ?? "These scores come from a deterministic simulator that returns scripted answers. They demonstrate the platform; they say nothing about any real model."}
    </div>
  );
}

export function CategoryTag({ value }: { value: string | null | undefined }) {
  if (!value) return <span className="font-mono text-xs text-muted">—</span>;
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span className="h-2 w-2 rounded-sm" style={{ background: CAT_COLOR[value] ?? "#71717a" }} aria-hidden />
      <span className="text-xs">{CATEGORY_LABEL[value] ?? value}</span>
    </span>
  );
}

export function ScoreBar({ value, label }: { value: number | null | undefined; label?: string }) {
  const v = value == null ? 0 : Math.max(0, Math.min(1, value));
  return (
    <div className="flex items-center gap-2" role="img" aria-label={`${label ?? "score"} ${value == null ? "n/a" : value.toFixed(2)}`}>
      <div className="h-1.5 w-24 shrink-0 rounded bg-line"><div className="h-1.5 rounded bg-accent" style={{ width: `${v * 100}%` }} /></div>
      <span className="font-mono text-xs">{value == null ? "—" : value.toFixed(2)}</span>
    </div>
  );
}

/** Horizontal bar scaled against `max` — used for latency / token / cost comparisons. */
export function MetricBar({ value, max, text }: { value: number | null | undefined; max: number; text: string }) {
  const p = value == null || !max ? 0 : Math.min(100, (value / max) * 100);
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-20 shrink-0 rounded bg-line"><div className="h-1.5 rounded bg-sky-400" style={{ width: `${p}%` }} /></div>
      <span className="font-mono text-xs">{text}</span>
    </div>
  );
}

export function StackedFailures({ dist }: { dist: Record<string, number> }) {
  const total = Object.values(dist).reduce((a, b) => a + b, 0);
  if (!total) return <span className="text-xs text-muted">no completed trials</span>;
  return (
    <div className="flex h-3 w-full min-w-32 overflow-hidden rounded bg-line" role="img"
      aria-label={Object.entries(dist).map(([k, v]) => `${CATEGORY_LABEL[k] ?? k}: ${v}`).join(", ")}>
      {Object.entries(dist).sort().map(([k, v]) => <div key={k} title={`${CATEGORY_LABEL[k] ?? k}: ${v}`} style={{ width: `${(v / total) * 100}%`, background: CAT_COLOR[k] ?? "#71717a" }} />)}
    </div>
  );
}

export function Legend({ cats }: { cats: string[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 px-4 pb-3 text-xs">
      {cats.map((c) => <li key={c}><CategoryTag value={c} /></li>)}
    </ul>
  );
}

export const pct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 100)}%`);
export const ms = (v: number | null | undefined) => (v == null ? "—" : v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${Math.round(v)} ms`);
export const usd = (v: number | null | undefined) => (v == null ? "—" : `$${v.toFixed(v < 0.01 ? 5 : 3)}`);
