export type ThemeChoice = "light" | "dark" | "system";
export const THEME_KEY = "verianvil.theme";

/** Runs in <head> before the first paint, so the page never flashes the wrong theme. */
export const THEME_SCRIPT = `(function(){try{var c=localStorage.getItem("${THEME_KEY}")||"system";var m=matchMedia("(prefers-color-scheme: dark)");
var a=function(){var v=localStorage.getItem("${THEME_KEY}")||c;document.documentElement.dataset.theme=v==="system"?(m.matches?"dark":"light"):v};
a();m.addEventListener("change",a);addEventListener("storage",a);window.__applyTheme=a}catch(e){}})()`;

export function readTheme(): ThemeChoice {
  const v = localStorage.getItem(THEME_KEY);
  return v === "light" || v === "dark" ? v : "system";
}

export function saveTheme(choice: ThemeChoice) {
  localStorage.setItem(THEME_KEY, choice);
  (window as unknown as { __applyTheme?: () => void }).__applyTheme?.();
}
