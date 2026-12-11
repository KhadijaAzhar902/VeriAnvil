import re

from app.qc.engine import QCContext, Rule, rule


@rule("EF-CFG-001", title="Container image is not pinned", category="configuration", severity="medium", confidence="confirmed",
      description="Policy: images need an explicit non-`latest` tag or a digest so runs are reproducible.",
      remediation="Use e.g. `python:3.12.7-slim` or `image@sha256:<digest>`.")
def image_unpinned(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        img = ctx.env(t).get("image")
        if img and "@sha256:" not in img:
            tag = img.rsplit(":", 1)[1] if ":" in img.rsplit("/", 1)[-1] else None
            if tag in (None, "latest"):
                yield r.finding(f"image '{img}' has no pinned tag", file="manifest.json", task=t.id, evidence={"image": img})


@rule("EF-CFG-002", title="No execution image configured", category="configuration", severity="high", confidence="confirmed",
      description="Neither the task nor `defaults.environment` names an image, so the task cannot be executed.",
      remediation="Set environment.image on the task or in defaults.")
def no_image(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        if not ctx.env(t).get("image"):
            yield r.finding("no environment.image resolved for task", file="manifest.json", task=t.id)


@rule("EF-CFG-003", title="Network configuration is inconsistent", category="configuration", severity="medium", confidence="confirmed",
      description="`network: allowlist` needs hosts; hosts with `network: none` are contradictory. Default is no network.",
      remediation="Align network mode and network_allowlist.")
def network(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        e = ctx.env(t)
        hosts = e.get("network_allowlist", [])
        if e.get("network") == "allowlist" and not hosts:
            yield r.finding("network is 'allowlist' but network_allowlist is empty", file="manifest.json", task=t.id)
        if e.get("network") == "none" and hosts:
            yield r.finding("network_allowlist given but network is 'none'", file="manifest.json", task=t.id, evidence={"hosts": hosts})


@rule("EF-CFG-004", title="Verifier timeout exceeds task timeout", category="configuration", severity="medium", confidence="confirmed",
      description="The verifier can never use more time than the task's overall timeout.",
      remediation="Lower verifier.timeout_s or raise environment.timeout_s.")
def verifier_timeout(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        v = t.spec.verifier
        total = ctx.env(t).get("timeout_s")
        if v and v.timeout_s and total and v.timeout_s > total:
            yield r.finding(f"verifier timeout {v.timeout_s}s > task timeout {total}s", file="manifest.json", task=t.id,
                            evidence={"verifier_timeout_s": v.timeout_s, "task_timeout_s": total})


@rule("EF-CFG-005", title="Unusually large resource request", category="configuration", severity="low", confidence="heuristic",
      description="Timeouts above 30 minutes or memory above 8 GiB are unusual for a benchmark task.",
      remediation="Confirm the request is intentional.")
def resource_outliers(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        e = ctx.env(t)
        if (e.get("timeout_s") or 0) > 1800 or (e.get("memory_mb") or 0) > 8192:
            yield r.finding("large resource request", file="manifest.json", task=t.id,
                            evidence={"timeout_s": e.get("timeout_s"), "memory_mb": e.get("memory_mb")})


PY_IN_TEXT = re.compile(r"python\s*(3\.\d{1,2})", re.I)
PY_IN_IMAGE = re.compile(r"python:?(3\.\d{1,2})", re.I)
LIMIT_RE = re.compile(r"(?:time limit|timeout|within|at most|no more than|up to)\D{0,15}(\d+)\s*(seconds?|secs?|s|minutes?|mins?)\b", re.I)


@rule("EF-CON-001", title="Instructions and image disagree on the Python version", category="consistency", severity="medium", confidence="heuristic",
      description="Instructions mention a Python minor version that differs from the one in the configured image tag.",
      remediation="Align the instructions with the image (or the image with the instructions).")
def python_version(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        n = ctx.ref(t.spec.instructions)
        text = ctx.pkg.text(n) if n else None
        img = ctx.env(t).get("image") or ""
        mi = PY_IN_IMAGE.search(img)
        for mt in PY_IN_TEXT.finditer(text or ""):
            if mi and mi.group(1) != mt.group(1):
                yield r.finding(f"instructions say Python {mt.group(1)}, image is {img}", file=n, task=t.id,
                                evidence={"instructions": mt.group(1), "image": img}, key=mt.group(1))


@rule("EF-CON-002", title="Instructions promise more time than the harness allows", category="consistency", severity="medium", confidence="heuristic",
      description="Instructions state a time limit larger than the configured task timeout; the run would be killed first.",
      remediation="Make the stated limit consistent with environment.timeout_s.")
def time_limit(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        n = ctx.ref(t.spec.instructions)
        text = ctx.pkg.text(n) if n else None
        total = ctx.env(t).get("timeout_s")
        for m in LIMIT_RE.finditer(text or ""):
            secs = int(m.group(1)) * (60 if m.group(2).lower().startswith("m") else 1)
            if total and secs > total:
                yield r.finding(f"instructions state {secs}s but task timeout is {total}s", file=n, task=t.id,
                                evidence={"stated_s": secs, "configured_s": total, "excerpt": m.group(0)}, key=m.group(0))
