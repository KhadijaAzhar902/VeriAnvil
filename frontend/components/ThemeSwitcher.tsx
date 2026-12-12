"use client";
import { useEffect, useState } from "react";
import { readTheme, saveTheme, type ThemeChoice } from "@/lib/theme";
import Icon from "./Icon";

const ICON: Record<ThemeChoice, string> = { light: "light", dark: "dark", system: "display" };
const OPTIONS: ThemeChoice[] = ["light", "dark", "system"];

/** Light / Dark / System radio group. `compact` cycles through them with one button (collapsed sidebar). */
export default function ThemeSwitcher({ compact = false }: { compact?: boolean }) {
  const [choice, setChoice] = useState<ThemeChoice | null>(null);
  useEffect(() => setChoice(readTheme()), []);
  const pick = (c: ThemeChoice) => { saveTheme(c); setChoice(c); };
  if (compact) {
    const current = choice ?? "system";
    const next = OPTIONS[(OPTIONS.indexOf(current) + 1) % OPTIONS.length];
    return (
      <button onClick={() => pick(next)} title={`Theme: ${current}. Switch to ${next}`} aria-label={`Theme: ${current}. Switch to ${next}`}
        className="flex h-8 w-8 items-center justify-center rounded-md text-muted hover:bg-subtle hover:text-fg">
        <Icon name={ICON[current]} />
      </button>
    );
  }
  return (
    <div role="radiogroup" aria-label="Appearance" className="grid grid-cols-3 gap-0.5 rounded-md border border-line bg-subtle p-0.5">
      {OPTIONS.map((o) => (
        <button key={o} role="radio" aria-checked={choice === o} aria-label={`${o} theme`} title={`${o} theme`} onClick={() => pick(o)}
          className={`flex h-7 items-center justify-center rounded ${choice === o ? "bg-panel text-fg shadow-sm" : "text-muted hover:text-fg"}`}>
          <Icon name={ICON[o]} />
        </button>
      ))}
    </div>
  );
}
