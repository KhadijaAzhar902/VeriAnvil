"""Checks a built or deployed public demo with Playwright: every page renders in both themes at desktop and mobile
widths with no console errors, failed requests or sideways scroll; filters, details and themes work; writes screenshots.

    python scripts/demo_check.py http://127.0.0.1:8765/VeriAnvil docs/screenshots"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

base = sys.argv[1].rstrip("/")
shots = Path(sys.argv[2])
index = json.loads((Path(__file__).resolve().parents[1] / "frontend/public/demo/index.json").read_text())
PAGES = ["/", "/research", "/overview", "/benchmarks", "/runs", "/executions", "/findings", "/rules", "/evaluations",
         "/regression", "/regression/versions", "/gates", "/analytics", "/system"]
PAGES += [f"/{kind}/{ids[0]}" for kind, ids in index.items()]
SHOT = {("/", "light", "desktop"): "demo-landing", ("/overview", "dark", "desktop"): "demo-dashboard-dark",
        ("/findings", "light", "desktop"): "demo-findings", (f"/executions/{index['executions'][0]}", "dark", "desktop"): "demo-execution-dark",
        (f"/evaluations/{index['evaluations'][0]}", "light", "desktop"): "demo-evaluation", ("/regression", "light", "desktop"): "demo-regression",
        ("/research", "dark", "desktop"): "demo-research-dark", ("/", "dark", "mobile"): "demo-mobile-dark"}
SIZES = {"desktop": {"width": 1280, "height": 860}, "mobile": {"width": 390, "height": 844}}
problems, renders, checks = [], 0, 0
demo_dir = Path(__file__).resolve().parents[1] / "frontend/public/demo"

def interact(browser):
    """Filters, search, expandable details, trace comparison, theme switching and disabled actions."""
    page = browser.new_page(viewport=SIZES["desktop"])
    page.on("pageerror", lambda e: problems.append(f"interaction error: {str(e)[:160]}"))

    def check(label, condition):
        global checks
        checks += 1
        if not condition:
            problems.append(f"interaction failed: {label}")

    def go(path):
        page.goto(base + path + "/", wait_until="networkidle")
        page.wait_for_timeout(300)

    rows = lambda: page.locator("main tbody tr").count()
    go("/findings")
    total = rows()
    page.select_option("[aria-label='Filter severity']", "critical")
    check("severity filter narrows findings", 0 < rows() < total)
    page.select_option("[aria-label='Filter severity']", "")
    page.fill("[aria-label='Search findings']", "zzz-no-such-finding")
    check("search shows an empty state", "No findings match." in page.inner_text("main"))
    go("/benchmarks")
    total = rows()
    page.fill("[aria-label='Search benchmarks']", "exec")
    check("benchmark search narrows", 0 < rows() < total)
    check("upload is disabled", page.locator("input[type=file]").count() == 0 and "disabled in the public demo" in page.inner_text("main"))
    page.locator("main tbody a").first.click()
    page.wait_for_load_state("networkidle")
    check("benchmark detail opens", "/benchmarks/" in page.url and page.locator("main h1").count() == 1)

    runs = json.loads((demo_dir / "runs.json").read_text())
    busiest = max(index["runs"], key=lambda i: json.loads((demo_dir / f"runs_{i}_findings.json").read_text())["total"])
    check("run list recorded", len(runs) > 0)
    go(f"/runs/{busiest}")
    options = page.locator("[aria-label='Findings'] li")
    total = options.count()
    options.nth(min(1, total - 1)).click()
    check("finding details expand with a fix", "Remediation" in page.inner_text("main") or "remediation" in page.inner_text("main").lower())
    page.fill("[aria-label='Search findings']", "zzz-no-such-finding")
    page.wait_for_timeout(900)
    check("run finding search filters", page.locator("[aria-label='Findings'] li").count() == 0)

    for run_id in index["evaluations"]:
        go(f"/evaluations/{run_id}")
        boxes = page.locator("table[aria-label='Trials'] input[type=checkbox]")
        if boxes.count() >= 8:
            break
    total = boxes.count()
    page.select_option("[aria-label='Filter task']", index=1)
    page.wait_for_timeout(600)
    check("task filter narrows trials", 0 < boxes.count() < total)
    page.locator("table[aria-label='Trials'] button").first.click()
    page.wait_for_timeout(600)
    check("trace opens", page.locator("[aria-label='Response']").count() >= 1)
    boxes.nth(0).check()
    boxes.nth(boxes.count() - 1).check()
    page.wait_for_timeout(900)
    check("side-by-side comparison", page.locator("[data-testid=compare]").count() == 1)
    page.fill("[aria-label='Search responses']", "def ")
    page.wait_for_timeout(1200)
    check("response text search", boxes.count() > 0)

    go("/rules")
    total = rows()
    page.fill("[aria-label='Filter rules']", "secret")
    check("rule filter narrows", rows() < total or total == 0)
    go("/analytics")
    check("analytics renders", "not part of the demo" not in page.inner_text("main"))
    go("/overview")
    for theme in ("dark", "light"):
        page.click(f"[aria-label='{theme} theme']")
        check(f"{theme} theme applies", page.evaluate("document.documentElement.dataset.theme") == theme)
    page.click("[aria-label='system theme']")
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(200)
    check("system theme follows the device", page.evaluate("document.documentElement.dataset.theme") == "dark")
    page.close()


with sync_playwright() as p:
    browser = p.chromium.launch()
    for theme in ("light", "dark"):
        for size, viewport in SIZES.items():
            ctx = browser.new_context(viewport=viewport)
            ctx.add_init_script(f"localStorage.setItem('verianvil.theme', '{theme}')")
            page = ctx.new_page()
            here = [""]
            page.on("console", lambda m: m.type == "error" and problems.append(f"{here[0]} console: {m.text[:160]}"))
            page.on("pageerror", lambda e: problems.append(f"{here[0]} error: {str(e)[:160]}"))
            page.on("response", lambda r: r.status >= 400 and problems.append(f"{here[0]} {r.status} {r.url[-110:]}"))
            page.on("request", lambda r: not r.url.startswith(base.rsplit('/VeriAnvil', 1)[0]) and not r.url.startswith("data:")
                    and problems.append(f"{here[0]} third-party or API request: {r.url[:100]}"))
            for path in PAGES:
                here[0] = f"{path} [{theme} {size}]"
                page.goto(base + (path if path == "/" else path + "/"), wait_until="networkidle")
                page.wait_for_timeout(250)
                renders += 1
                if not page.locator("main h1").count():
                    problems.append(f"{here[0]}: no heading")
                if "Loading…" in page.inner_text("main"):
                    problems.append(f"{here[0]}: stuck loading")
                if page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"):
                    problems.append(f"{here[0]}: sideways scroll")
                if page.evaluate("document.documentElement.dataset.theme") != theme:
                    problems.append(f"{here[0]}: theme not applied")
                if (path, theme, size) in SHOT:
                    page.screenshot(path=shots / f"{SHOT[(path, theme, size)]}.png")
            ctx.close()
    interact(browser)
    browser.close()

print(f"{renders} renders, {checks} interaction checks, {len(problems)} problems")
for line in sorted(set(problems))[:40]:
    print(" ", line)
sys.exit(1 if problems else 0)
