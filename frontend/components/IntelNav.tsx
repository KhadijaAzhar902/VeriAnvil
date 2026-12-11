"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

const TABS = [
  { href: "/regression", label: "Evaluation regression" },
  { href: "/regression/versions", label: "Version diff" },
  { href: "/gates", label: "Quality gates" },
  { href: "/analytics", label: "Analytics" },
];

/** Sub-navigation shared by the Phase 5 workspace pages. */
export default function IntelNav() {
  const path = usePathname();
  return (
    <nav aria-label="Regression intelligence" className="flex gap-1 overflow-x-auto border-b border-line px-4 md:px-8">
      {TABS.map((t) => {
        const active = t.href === "/regression" ? path === "/regression" : path.startsWith(t.href);
        return (
          <Link key={t.href} href={t.href} aria-current={active ? "page" : undefined}
            className={`whitespace-nowrap border-b-2 px-3 py-2 text-sm transition-colors ${active ? "border-accent text-fg" : "border-transparent text-muted hover:text-fg"}`}>{t.label}</Link>
        );
      })}
    </nav>
  );
}
