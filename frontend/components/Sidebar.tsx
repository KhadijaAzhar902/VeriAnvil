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
  { href: "/findings", label: "Findings" },
  { href: "/system", label: "System" },
];

export default function Sidebar() {
  const path = usePathname();
  const { data, error } = useApi(getHealth, 10000);
  const state = error ? "error: unreachable" : (data?.status ?? "…");
  return (
    <aside className="sticky top-0 flex h-screen w-52 shrink-0 flex-col border-r border-line bg-panel">
      <div className="px-5 py-5 text-sm font-semibold tracking-tight">
        <span className="text-accent">▲</span> EvalForge
      </div>
      <nav className="flex-1 space-y-0.5 px-2">
        {NAV.map((n) => {
          const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
          return (
            <Link key={n.href} href={n.href}
              className={`block rounded px-3 py-1.5 transition-colors ${active ? "bg-line text-fg" : "text-muted hover:text-fg"}`}>
              {n.label}
            </Link>
          );
        })}
      </nav>
      <div className="border-t border-line px-5 py-3 text-xs text-muted">
        <div className="mb-1">API</div>
        <Status value={state} />
      </div>
    </aside>
  );
}
