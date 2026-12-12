"""Browser check of the running UI in both themes at desktop and mobile widths, with screenshots.

    pip install playwright && playwright install chromium
    python scripts/ui_check.py OUT_DIR [--web http://127.0.0.1:3000] [--api http://127.0.0.1:8000]

Uses whatever data the running backend has. Exits non-zero on a failed check.
"""
import argparse
import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

VIEWPORTS = {"desktop": {"width": 1440, "height": 900}, "mobile": {"width": 390, "height": 844}}
# WCAG relative-luminance contrast of each foreground token against the page and panel backgrounds
CONTRAST_JS = """() => {
  const css = getComputedStyle(document.documentElement);
  const lum = (raw) => { let h = raw.trim().slice(1); if (h.length === 3) h = [...h].map(x => x + x).join(''); const n = parseInt(h, 16);
    const c = [n >> 16, (n >> 8) & 255, n & 255].map(v => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };
  const ratio = (a, b) => { const [x, y] = [lum(css.getPropertyValue(a)), lum(css.getPropertyValue(b))].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const out = {};
  for (const fg of ['fg', 'muted', 'accent', 'ok', 'warn', 'severe', 'danger', 'info', 'special'])
    out[fg] = Math.min(ratio('--' + fg, '--bg'), ratio('--' + fg, '--panel'));
  out['accent-fg on accent'] = ratio('--accent-fg', '--accent');
  return out;
}"""


def get(url):
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.load(r)


def pages(api):
    out = {"overview": "/", "benchmarks": "/benchmarks", "findings": "/findings", "executions": "/executions",
           "evaluations": "/evaluations", "regression": "/regression", "versions": "/regression/versions",
           "gates": "/gates", "analytics": "/analytics", "rules": "/rules", "runs": "/runs", "system": "/system"}
    for name, path, route in (("benchmark", "/api/v1/benchmarks", "/benchmarks/"), ("run", "/api/v1/runs", "/runs/"),
                              ("execution", "/api/v1/execution/runs", "/executions/"),
                              ("evaluation", "/api/v1/evaluations/runs", "/evaluations/")):
        try:
            rows = get(api + path)
            out[name] = route + rows[0]["id"]
        except Exception as e:  # noqa: BLE001 - reported, not hidden
            print(f"note: no {name} detail page checked ({e})")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--web", default="http://127.0.0.1:3000")
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    failures, checked = [], 0
    targets = pages(args.api)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for theme in ("light", "dark"):
            for size, viewport in VIEWPORTS.items():
                ctx = browser.new_context(viewport=viewport, color_scheme=theme)  # theme comes from "system"
                page = ctx.new_page()
                errors = []
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: errors.append(str(e)))
                for name, path in targets.items():
                    errors.clear()
                    page.goto(args.web + path, wait_until="domcontentloaded")
                    where = f"{theme}/{size}{path}"
                    if page.evaluate("document.documentElement.dataset.theme") != theme:
                        failures.append(f"{where}: theme not applied before content")
                    page.wait_for_load_state("networkidle", timeout=15000)
                    page.wait_for_timeout(400)
                    over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    if over > 0:
                        failures.append(f"{where}: page scrolls sideways by {over}px")
                    if errors:
                        failures.append(f"{where}: console errors: {errors[:2]}")
                    page.screenshot(path=args.out / f"{name}-{theme}-{size}.png")
                    checked += 1
                if size == "desktop":
                    low = {k: round(v, 2) for k, v in page.evaluate(CONTRAST_JS).items() if v < 4.5}
                    if low:
                        failures.append(f"{theme}: contrast below 4.5:1 {low}")
                ctx.close()

        # preference persistence, override of the system setting, keyboard reach, sidebar and mobile menu
        ctx = browser.new_context(viewport=VIEWPORTS["desktop"], color_scheme="light")
        page = ctx.new_page()
        page.goto(args.web)
        page.get_by_role("radio", name="dark theme").click()
        page.reload(wait_until="domcontentloaded")
        if page.evaluate("document.documentElement.dataset.theme") != "dark":
            failures.append("explicit dark choice not kept across reload")
        page.get_by_role("radio", name="system theme").click()
        page.emulate_media(color_scheme="dark")
        page.wait_for_timeout(200)
        if page.evaluate("document.documentElement.dataset.theme") != "dark":
            failures.append("system choice does not follow the OS setting")
        page.get_by_role("button", name="Collapse sidebar").click()
        page.reload(wait_until="networkidle")
        if page.get_by_role("button", name="Expand sidebar").count() != 1:
            failures.append("collapsed sidebar not remembered")
        page.screenshot(path=args.out / "overview-collapsed-dark-desktop.png")
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement.textContent") != "Skip to content":
            failures.append("first Tab does not reach the skip link")
        ctx.close()
        ctx = browser.new_context(viewport=VIEWPORTS["mobile"])
        page = ctx.new_page()
        page.goto(args.web, wait_until="networkidle")
        page.get_by_role("button", name="Toggle navigation").click()
        page.get_by_role("link", name="Findings").click()
        page.wait_for_url("**/findings")
        ctx.close()
        browser.close()
    print(f"{checked} page renders checked across {len(targets)} pages")
    print("\n".join(failures) or "all checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
