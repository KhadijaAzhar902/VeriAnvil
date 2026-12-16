"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { getHealth } from "@/lib/api";
import { DEMO } from "@/lib/demo";
import { useApi } from "@/lib/useApi";
import Icon from "./Icon";
import Logo from "./Logo";
import ThemeSwitcher from "./ThemeSwitcher";
import { Status } from "./ui";

const NAV = [
  { group: "Integrity", items: [...(DEMO ? [["/", "Home", "overview"], ["/research", "Research", "rules"]] : []), [DEMO ? "/overview" : "/", "Overview", "overview"], ["/benchmarks", "Benchmarks", "benchmarks"], ["/runs", "QC runs", "runs"],
    ["/executions", "Executions", "executions"], ["/findings", "Findings", "findings"], ["/rules", "Rules", "rules"]] },
  { group: "Evaluation", items: [["/evaluations", "Evaluations", "evaluations"], ["/regression", "Regression", "regression"],
    ["/gates", "Gates", "gates"], ["/analytics", "Analytics", "analytics"]] },
  { group: "Platform", items: [["/system", "System", "system"]] },
];
const KEY = "verianvil.sidebar";

export default function Sidebar() {
  const path = usePathname();
  const { data, error } = useApi(getHealth, 10000);
  const state = error ? "error: unreachable" : (data?.status ?? "…");
  const [collapsed, setCollapsed] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => setCollapsed(localStorage.getItem(KEY) === "collapsed"), []);
  useEffect(() => setOpen(false), [path]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, []);
  const toggle = () => { localStorage.setItem(KEY, collapsed ? "open" : "collapsed"); setCollapsed(!collapsed); };
  const narrow = collapsed ? "md:hidden" : "";

  return (
    <aside className={`sticky top-0 z-30 flex shrink-0 flex-col border-b border-line bg-panel md:h-screen md:border-b-0 md:border-r ${collapsed ? "md:w-14" : "md:w-56"}`}>
      <div className={`flex items-center justify-between gap-2 px-3 py-3 md:py-4 ${collapsed ? "md:flex-col" : ""}`}>
        <Link href="/" className="flex items-center gap-2 text-sm font-semibold tracking-tight" aria-label="VeriAnvil overview">
          <Logo /><span className={narrow}>VeriAnvil</span>
        </Link>
        <button onClick={toggle} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="hidden h-7 w-7 items-center justify-center rounded-md text-muted hover:bg-subtle hover:text-fg md:flex">
          <Icon name={collapsed ? "expand" : "collapse"} />
        </button>
        <button onClick={() => setOpen(!open)} aria-expanded={open} aria-controls="primary-nav" aria-label="Toggle navigation"
          className="flex h-8 w-8 items-center justify-center rounded-md text-muted hover:bg-subtle hover:text-fg md:hidden">
          <Icon name={open ? "close" : "menu"} />
        </button>
      </div>
      <nav id="primary-nav" aria-label="Primary" className={`${open ? "block" : "hidden"} max-h-[70vh] flex-1 overflow-y-auto px-2 pb-3 md:block md:max-h-none`}>
        {NAV.map((g) => (
          <div key={g.group} className="mb-3">
            <div className={`px-2 pb-1 text-[11px] font-medium text-muted ${narrow}`}>{g.group}</div>
            {g.items.map(([href, label, icon]) => {
              const active = href === "/" ? path === "/" : path.startsWith(href);
              return (
                <Link key={href} href={href} aria-current={active ? "page" : undefined} title={label}
                  className={`flex items-center gap-2.5 rounded-md px-2 py-1.5 ${collapsed ? "md:justify-center" : ""} ${active ? "bg-subtle font-medium text-fg" : "text-muted hover:bg-subtle hover:text-fg"}`}>
                  <span className={active ? "text-accent" : ""}><Icon name={icon} /></span><span className={narrow}>{label}</span>
                </Link>
              );
            })}
          </div>
        ))}
      </nav>
      <div className={`${open ? "block" : "hidden"} space-y-3 border-t border-line p-3 text-xs text-muted md:block ${collapsed ? "md:flex md:flex-col md:items-center md:px-1" : ""}`}>
        <div className={`flex items-center justify-between ${narrow}`}><span>{DEMO ? "Demo snapshot" : "API"}</span>{DEMO ? <span>read-only</span> : <Status value={state} />}</div>
        <div className={narrow}><ThemeSwitcher /></div>
        {collapsed && <div className="hidden md:block"><ThemeSwitcher compact /></div>}
      </div>
    </aside>
  );
}
