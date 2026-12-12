"use client";
import { useMemo, useRef, useState, type ReactNode } from "react";

export const PALETTE = ["var(--accent)", "var(--ok)", "var(--warn)", "#db2777", "var(--special)", "#0e9bb5", "var(--severe)", "#65a30d"];

export type Pt = { x: number; y: number | null; label?: string; meta?: string };
export type Series = { key: string; label: string; color?: string; dashed?: boolean; points: Pt[] };

const W = 720, PAD = { l: 52, r: 16, t: 12, b: 28 };

function niceTicks(lo: number, hi: number, n = 4): number[] {
  if (hi === lo) return [lo];
  const step = (hi - lo) / n;
  return Array.from({ length: n + 1 }, (_, i) => +(lo + step * i).toPrecision(6));
}

/** Interactive SVG line chart (no dependency): legend toggles series, hover/focus shows a tooltip, points are keyboard-focusable. */
export function LineChart({ series, height = 240, yFormat = (v: number) => v.toFixed(2), xFormat = (v: number) => new Date(v).toLocaleDateString(), yMin, yMax, empty = "No data in range", label }: {
  series: Series[]; height?: number; yFormat?: (v: number) => string; xFormat?: (v: number) => string; yMin?: number; yMax?: number; empty?: string; label: string;
}) {
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [tip, setTip] = useState<{ x: number; y: number; s: Series; p: Pt; color: string } | null>(null);
  const ref = useRef<SVGSVGElement>(null);
  const vis = series.filter((s) => !hidden.has(s.key));
  const pts = vis.flatMap((s) => s.points.filter((p) => p.y != null));
  const dom = useMemo(() => {
    if (!pts.length) return null;
    const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y as number);
    let x0 = Math.min(...xs), x1 = Math.max(...xs);
    if (x0 === x1) { x0 -= 3600e3; x1 += 3600e3; }
    let y0 = yMin ?? Math.min(...ys), y1 = yMax ?? Math.max(...ys);
    if (y0 === y1) { y0 -= 0.5; y1 += 0.5; }
    return { x0, x1, y0, y1 };
  }, [pts, yMin, yMax]);
  const colorOf = (s: Series) => s.color ?? PALETTE[series.indexOf(s) % PALETTE.length];
  if (!series.length || !dom) return <p className="px-4 py-10 text-center text-muted">{empty}</p>;
  const iw = W - PAD.l - PAD.r, ih = height - PAD.t - PAD.b;
  const sx = (v: number) => PAD.l + ((v - dom.x0) / (dom.x1 - dom.x0)) * iw;
  const sy = (v: number) => PAD.t + ih - ((v - dom.y0) / (dom.y1 - dom.y0)) * ih;
  const xt = niceTicks(dom.x0, dom.x1, Math.min(4, Math.max(1, new Set(pts.map((p) => p.x)).size - 1)));
  return (
    <div className="relative p-3">
      <svg ref={ref} viewBox={`0 0 ${W} ${height}`} role="img" aria-label={label} className="h-auto w-full" onMouseLeave={() => setTip(null)}>
        {niceTicks(dom.y0, dom.y1).map((t) => (
          <g key={t}><line x1={PAD.l} x2={W - PAD.r} y1={sy(t)} y2={sy(t)} stroke="var(--line)" strokeWidth={1} />
            <text x={PAD.l - 8} y={sy(t) + 4} textAnchor="end" fontSize={11} fill="var(--muted)">{yFormat(t)}</text></g>
        ))}
        {xt.map((t) => <text key={t} x={sx(t)} y={height - 8} textAnchor="middle" fontSize={11} fill="var(--muted)">{xFormat(t)}</text>)}
        {vis.map((s) => {
          const c = colorOf(s);
          const real = s.points.filter((p) => p.y != null).sort((a, b) => a.x - b.x);
          return (
            <g key={s.key}>
              {real.length > 1 && <polyline fill="none" stroke={c} strokeWidth={2} strokeDasharray={s.dashed ? "5 4" : undefined} points={real.map((p) => `${sx(p.x)},${sy(p.y as number)}`).join(" ")} />}
              {real.map((p, i) => (
                <circle key={i} cx={sx(p.x)} cy={sy(p.y as number)} r={tip?.p === p ? 6 : 4} fill={c} stroke="var(--panel)" strokeWidth={1.5} tabIndex={0}
                  aria-label={`${s.label}: ${yFormat(p.y as number)} at ${xFormat(p.x)}${p.label ? `, ${p.label}` : ""}`}
                  onMouseEnter={() => setTip({ x: sx(p.x), y: sy(p.y as number), s, p, color: c })} onFocus={() => setTip({ x: sx(p.x), y: sy(p.y as number), s, p, color: c })} onBlur={() => setTip(null)} />
              ))}
            </g>
          );
        })}
      </svg>
      {tip && (
        <div role="status" className="pointer-events-none absolute z-10 max-w-60 rounded border border-line bg-bg px-2 py-1 text-xs shadow-lg"
          style={{ left: `${(tip.x / W) * 100}%`, top: `${(tip.y / height) * 100}%`, transform: "translate(-50%, -125%)" }}>
          <div className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: tip.color }} /><span className="font-mono">{tip.s.label}</span></div>
          <div className="font-mono">{yFormat(tip.p.y as number)} · {xFormat(tip.p.x)}</div>
          {tip.p.label && <div className="text-muted">{tip.p.label}</div>}
          {tip.p.meta && <div className="text-muted">{tip.p.meta}</div>}
        </div>
      )}
      <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs">
        {series.map((s) => (
          <li key={s.key}>
            <button aria-pressed={!hidden.has(s.key)} onClick={() => setHidden((h) => { const n = new Set(h); if (n.has(s.key)) n.delete(s.key); else n.add(s.key); return n; })}
              className={`flex items-center gap-1.5 rounded px-1 hover:bg-line/60 ${hidden.has(s.key) ? "opacity-40" : ""}`}>
              <span className="h-2 w-3 rounded-sm" style={{ background: colorOf(s) }} />{s.label}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Diverging colour for a score delta: red = worse, green = better, neutral grey for "no comparison". */
export function deltaColor(d: number | null, max = 0.5): string {
  if (d == null) return "transparent";
  const a = Math.min(1, Math.abs(d) / max);
  const alpha = 0.18 + a * 0.62;
  const tint = (c: string, pct: number) => `color-mix(in srgb, var(${c}) ${Math.round(pct * 100)}%, transparent)`;
  return d < 0 ? tint("--danger", alpha * 0.7) : d > 0 ? tint("--ok", alpha * 0.7) : tint("--neutral", 0.15);
}
export const HATCH = "repeating-linear-gradient(135deg, rgba(148,163,184,.18) 0 4px, transparent 4px 8px)";

export function Heatmap({ rows, cols, cell, onPick, selected, caption }: {
  rows: string[]; cols: { key: string; label: ReactNode }[]; caption: string; selected?: string | null;
  cell: (row: string, col: string) => { delta: number | null; text: string; title: string; hatched?: boolean } | null; onPick?: (row: string, col: string) => void;
}) {
  return (
    <div className="overflow-x-auto p-3">
      <table className="w-full min-w-[26rem] border-separate border-spacing-1" aria-label={caption}>
        <thead><tr><th className="px-2 py-1 text-left text-xs font-medium text-muted">Task</th>{cols.map((c) => <th key={c.key} className="px-2 py-1 text-center text-xs font-medium text-muted">{c.label}</th>)}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r}>
              <td className="whitespace-nowrap px-2 py-1 font-mono text-xs">{r}</td>
              {cols.map((c) => {
                const v = cell(r, c.key);
                const id = `${r}|${c.key}`;
                return (
                  <td key={c.key} className="p-0">
                    {!v ? <div className="rounded px-2 py-2 text-center text-xs text-muted">—</div> : (
                      <button onClick={() => onPick?.(r, c.key)} title={v.title} aria-label={v.title} aria-pressed={selected === id}
                        className={`w-full rounded px-2 py-2 text-center font-mono text-xs transition-shadow hover:ring-1 hover:ring-fg/40 ${selected === id ? "ring-2 ring-fg" : ""}`}
                        style={{ background: v.hatched ? HATCH : deltaColor(v.delta) }}>{v.text}</button>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-2 flex flex-wrap items-center gap-3 px-1 text-[11px] text-muted">
        <span className="flex items-center gap-1"><span className="h-3 w-6 rounded" style={{ background: deltaColor(-0.5) }} />worse</span>
        <span className="flex items-center gap-1"><span className="h-3 w-6 rounded" style={{ background: deltaColor(0) }} />unchanged</span>
        <span className="flex items-center gap-1"><span className="h-3 w-6 rounded" style={{ background: deltaColor(0.5) }} />better</span>
        <span className="flex items-center gap-1"><span className="h-3 w-6 rounded" style={{ background: HATCH }} />not compared (insufficient / incomparable / missing)</span>
      </div>
    </div>
  );
}

export function Bars({ items, max, fmt = (v: number) => String(v), color = "var(--accent)" }: { items: { key: string; value: number; sub?: string }[]; max?: number; fmt?: (v: number) => string; color?: string }) {
  const m = max ?? Math.max(1e-9, ...items.map((i) => i.value));
  return (
    <ul className="space-y-2 p-4">
      {items.map((i) => (
        <li key={i.key}>
          <div className="mb-0.5 flex justify-between gap-2 text-xs"><span className="truncate font-mono" title={i.key}>{i.key}</span><span className="shrink-0 font-mono text-muted">{fmt(i.value)}{i.sub ? ` · ${i.sub}` : ""}</span></div>
          <div className="h-1.5 rounded bg-line"><div className="h-1.5 rounded" style={{ width: `${Math.min(100, (i.value / m) * 100)}%`, background: color }} /></div>
        </li>
      ))}
    </ul>
  );
}
