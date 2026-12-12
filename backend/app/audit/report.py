"""Human-readable pre-delivery report. Pure function of the JSON report."""
from __future__ import annotations


def _cell(s: str) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def markdown(r: dict) -> str:
    tasks = r["tasks"]
    findings = [f for t in tasks for f in t["findings"]]
    audited = [t for t in tasks if t["status"] == "audited"]
    confirmed_tasks = {f["task"] for f in findings if f["confidence"] == "confirmed"}
    out = ["# Verifier audit: pre-delivery report", "",
           f"Generated {r['generated_at']} | runtime image `{r['image']}` | probe inputs {'used' if r['probes_used'] else 'NOT used'}", "",
           f"* Tasks: {len(tasks)}; audited: {len(audited)}; not audited: {len(tasks) - len(audited)}",
           f"* Tasks with at least one confirmed defect: {len(confirmed_tasks)}",
           f"* Findings: {sum(f['confidence'] == 'confirmed' for f in findings)} confirmed, {sum(f['confidence'] == 'heuristic' for f in findings)} heuristic",
           f"* Sandbox jobs: {r['sandbox_jobs']}", "",
           "A task with no findings passed these checks only. This is not proof that its verifier is correct.", "",
           "| Task | Status | Confirmed | Heuristic |", "|---|---|---|---|"]
    for t in tasks:
        c = sorted({f["defect"] for f in t["findings"] if f["confidence"] == "confirmed"})
        h = sorted({f["defect"] for f in t["findings"] if f["confidence"] == "heuristic"})
        out.append(f"| {_cell(t['task'])} | {t['status']} | {', '.join(c)} | {', '.join(h)} |")
    out += ["", "## Findings", ""]
    for f in findings:
        out += [f"### `{f['id']}` ({f['confidence']})", "", f["message"], ""]
        if lic := f["evidence"].get("licence"):
            out += [f"Why the variant is valid: {lic}", ""]
        for w in f["evidence"].get("witnesses", [])[:2]:
            out += [f"`{w['variant']}`: {w['description']} -> {w['outcome']}"]
            if w.get("differs_on"):
                d = w["differs_on"][0]
                out += [f"  differs on input `{d['input']}`: `{d['observed']}`"]
            out += ["", "```diff", w["diff"][:800], "```", ""]
        out += [f"Reproduce: `python -m app.audit reproduce report.json {f['id']}`", ""]
    skipped = [t for t in tasks if t["status"] != "audited"]
    if skipped:
        out += ["## Not audited", ""] + [f"* {t['task']}: {'; '.join(t['blockers']) or t['status']}" for t in skipped] + [""]
    out += ["## Coverage and limitations", "",
            "* Python solutions and pytest verifiers only; task Dockerfiles are not built.",
            "* Under-specification (tests demanding behaviour the instruction never states) is not detected.",
            "* Alternative solutions are limited to mechanical variants; a different valid algorithm is not generated.",
            "* Confirmed weak-verifier findings depend on the probe inputs being within the instructed input domain.", ""]
    return "\n".join(out)
