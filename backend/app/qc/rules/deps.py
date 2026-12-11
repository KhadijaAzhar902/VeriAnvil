import ast
import re
import sys

from app.qc.engine import QCContext, Rule, TaskCtx, rule
from app.qc.rules._util import solution_path, task_py

REQ_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(===|==|~=|!=|>=|<=|>|<)?\s*([A-Za-z0-9*+!._-]+)?\s*(;.*)?$")
ALIASES = {"yaml": "pyyaml", "pil": "pillow", "cv2": "opencv-python", "sklearn": "scikit-learn", "bs4": "beautifulsoup4",
           "dateutil": "python-dateutil", "attr": "attrs", "jwt": "pyjwt", "serial": "pyserial", "dotenv": "python-dotenv"}
IMPLIED = {"pytest", "_pytest", "pluggy"}


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def declared(ctx: QCContext, t: TaskCtx) -> list[dict]:
    """Every dependency declaration for a task: manifest list + dependency files."""
    out = []
    for i, spec in enumerate(t.spec.dependencies.python):
        out.append({"spec": spec, "file": "manifest.json", "line": None})
    for p in t.spec.dependencies.files:
        n = ctx.ref(p)
        text = ctx.pkg.text(n) if n and ctx.pkg.has(n) else None
        for ln, line in enumerate((text or "").splitlines(), 1):
            line = line.split("#", 1)[0].strip()
            if line and not line.startswith(("-", "http", "git+", ".")):
                out.append({"spec": line, "file": n, "line": ln})
    parsed = []
    for d in out:
        m = REQ_RE.match(d["spec"])
        d["match"] = m
        d["name"] = norm(m.group(1)) if m else None
        d["op"] = m.group(3) if m else None
        d["ver"] = m.group(4) if m else None
        parsed.append(d)
    return parsed


@rule("EF-DEP-001", title="Python dependency is not exactly pinned", category="dependency", severity="medium", confidence="confirmed",
      description="Policy: Python dependencies must be pinned with '==' so benchmark results are reproducible.",
      remediation="Pin the dependency to an exact version, e.g. `requests==2.32.3`.")
def unpinned(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        for d in declared(ctx, t):
            if d["match"] and not (d["op"] in ("==", "===") and d["ver"] and "*" not in d["ver"]):
                yield r.finding(f"'{d['spec']}' is not pinned to an exact version", file=d["file"], task=t.id,
                                evidence={"spec": d["spec"], "line": d["line"]}, key=d["spec"])


@rule("EF-DEP-002", title="Conflicting pins for the same package", category="dependency", severity="high", confidence="confirmed",
      description="The same package is pinned to different versions across the manifest and dependency files.",
      remediation="Keep exactly one pin per package.")
def conflicting(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        pins: dict[str, set[str]] = {}
        for d in declared(ctx, t):
            if d["match"] and d["op"] == "==" and d["ver"]:
                pins.setdefault(d["name"], set()).add(d["ver"])
        for name, vs in pins.items():
            if len(vs) > 1:
                yield r.finding(f"'{name}' pinned to {sorted(vs)}", file="manifest.json", task=t.id,
                                evidence={"package": name, "versions": sorted(vs)}, key=name)


@rule("EF-DEP-003", title="Imported package is not a declared dependency", category="dependency", severity="medium", confidence="heuristic",
      description="Static import analysis found a third-party module that is neither in the standard library, "
                  "part of the package, nor declared in dependencies. The task may fail at runtime (no network in sandbox).",
      remediation="Declare the package (pinned) in dependencies.python or a dependency file.")
def undeclared_imports(ctx: QCContext, r: Rule):
    local = {seg.removesuffix(".py") for p in ctx.pkg.files for seg in p.split("/")}
    for t in ctx.valid_tasks:
        have = {d["name"] for d in declared(ctx, t) if d["name"]}
        files = task_py(ctx, t, roles=("test", "verifier", "reference_solution"))
        if (sp := solution_path(ctx, t)) and sp.endswith(".py") and sp not in files:
            files.append(sp)
        for f in files:
            tree = ctx.py_ast(f)
            if not tree:
                continue
            for node in ast.walk(tree):
                mods = [(a.name, node.lineno) for a in node.names] if isinstance(node, ast.Import) else (
                    [(node.module, node.lineno)] if isinstance(node, ast.ImportFrom) and node.module and node.level == 0 else [])
                for mod, line in mods:
                    top = mod.split(".")[0]
                    if top in sys.stdlib_module_names or top in local or top in IMPLIED:
                        continue
                    if norm(top) in have or ALIASES.get(top.lower()) in have:
                        continue
                    yield r.finding(f"{f}:{line} imports '{top}' which is not declared", file=f, task=t.id,
                                    evidence={"module": top, "line": line}, key=f"{f}:{top}")


@rule("EF-DEP-004", title="Unparseable dependency specifier", category="dependency", severity="high", confidence="confirmed",
      description="A dependency line does not match the PEP 508 name/operator/version form.",
      remediation="Correct the specifier, e.g. `numpy==1.26.4`.")
def unparseable(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        for d in declared(ctx, t):
            if not d["match"]:
                yield r.finding(f"cannot parse dependency '{d['spec']}'", file=d["file"], task=t.id,
                                evidence={"spec": d["spec"], "line": d["line"]}, key=d["spec"])
