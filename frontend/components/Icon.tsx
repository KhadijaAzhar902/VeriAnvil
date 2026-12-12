/** Small stroke icons, drawn for this project. */
const PATHS: Record<string, string> = {
  overview: "M3 3h6v6H3zM11 3h6v4h-6zM11 9h6v8h-6zM3 11h6v6H3z",
  benchmarks: "M3 6l7-3 7 3-7 3zM3 10l7 3 7-3M3 14l7 3 7-3",
  runs: "M4 4h12M4 10h12M4 16h7",
  executions: "M3 4h14v12H3zM6 8l2 2-2 2M10 12h4",
  findings: "M10 3l8 14H2zM10 8v4M10 14.5v.1",
  rules: "M4 5l1.5 1.5L8 4M4 11l1.5 1.5L8 10M11 5h6M11 11h6M4 16h13",
  evaluations: "M4 16V9M10 16V4M16 16v-5",
  regression: "M3 6l5 5 3-3 6 6M17 10v4h-4",
  gates: "M10 2l6 3v5c0 4-3 6.5-6 8-3-1.5-6-4-6-8V5zM7.5 10l2 2 3.5-4",
  analytics: "M3 17h14M5 13l3-4 3 2 4-6",
  system: "M3 5h14v4H3zM3 11h14v4H3zM6 7h.1M6 13h.1",
  menu: "M3 5h14M3 10h14M3 15h14",
  close: "M5 5l10 10M15 5L5 15",
  collapse: "M12 5l-5 5 5 5",
  expand: "M8 5l5 5-5 5",
  light: "M10 6.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zM10 2v2M10 16v2M2 10h2M16 10h2M4.3 4.3l1.4 1.4M14.3 14.3l1.4 1.4M4.3 15.7l1.4-1.4M14.3 5.7l1.4-1.4",
  dark: "M16 12.5A6.5 6.5 0 0 1 7.5 4 6.5 6.5 0 1 0 16 12.5z",
  display: "M3 4h14v10H3zM7 17h6M10 14v3",
};

export default function Icon({ name }: { name: string }) {
  return (
    <svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden className="shrink-0">
      <path d={PATHS[name] ?? ""} />
    </svg>
  );
}
