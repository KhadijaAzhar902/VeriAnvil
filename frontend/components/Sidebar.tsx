"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { getHealth } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Status } from "./ui";

const NAV = [
  { href: "/", label: "Overview" },
  { href: "/benchmarks", label: "Benchmarks" },
  { href: "/runs", label: "Runs" },
  { href: "/executions", label: "Executions" },
  { href: "/evaluations", label: "Evaluations" },
  { href: "/regression", label: "Regression" },
  { href: "/gates", label: "Gates" },
  { href: "/analytics", label: "Analytics" },
  { href: "/findings", label: "Findings" },
  { href: "/rules", label: "Rules" },
  { href: "/system", label: "System" },
];

export default function Sidebar() {
  const path = usePathname();
  const { data, error } = useApi(getHealth, 10000);
  const state = error ? "error: unreachable" : (data?.status ?? "…");
  return (
    <aside className="sticky top-0 z-20 flex shrink-0 flex-row items-center gap-2 border-b border-line bg-panel px-3 md:h-screen md:w-52 md:flex-col md:items-stretch md:gap-0 md:border-b-0 md:border-r md:px-0">
      <div className="px-2 py-3 text-sm font-semibold tracking-tight md:px-5 md:py-5">
        <span className="text-accent">▲</span> EvalForge
      </div>
      <nav aria-label="Primary" className="flex flex-1 gap-0.5 overflow-x-auto md:flex-col md:px-2">
        {NAV.map((n) => {
          const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
          return (
            <Link key={n.href} href={n.href} aria-current={active ? "page" : undefined}
              className={`whitespace-nowrap rounded px-3 py-1.5 transition-colors ${active ? "bg-line text-fg" : "text-muted hover:text-fg"}`}>
              {n.label}
            </Link>
          );
        })}
      </nav>
      <div className="hidden border-t border-line px-5 py-3 text-xs text-muted md:block">
        <div className="mb-1">API</div>
        <Status value={state} />
      </div>
    </aside>
  );
}
