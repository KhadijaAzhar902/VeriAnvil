import difflib
import posixpath

from app.qc.engine import QCContext, Rule, rule
from app.qc.rules._util import task_py

TEXT_ROLES = {"instructions", "reference_solution", "test", "verifier", "rubric", "dependency_file"}


@rule("EF-PKG-001", title="Manifest is not a JSON object", category="manifest", severity="critical", confidence="confirmed",
      description="manifest.json must contain a JSON object at its root.",
      remediation="Make manifest.json a JSON object following the v1.0 schema (GET /api/v1/schema/manifest).")
def manifest_not_object(ctx: QCContext, r: Rule):
    if not isinstance(ctx.raw, dict):
        yield r.finding(f"manifest root is {type(ctx.raw).__name__}, expected object", file="manifest.json")


@rule("EF-PKG-002", title="Manifest schema violation", category="manifest", severity="high", confidence="confirmed",
      description="A field of manifest.json violates the v1.0 schema (wrong type, bad pattern, unknown field, missing field).",
      remediation="Fix the field named in the evidence so the manifest validates against the published JSON Schema.")
def manifest_schema(ctx: QCContext, r: Rule):
    if not isinstance(ctx.raw, dict):
        return
    for i in ctx.parsed.issues:
        yield r.finding(f"{i.loc}: {i.message}", file="manifest.json", evidence={"location": i.loc, "error_type": i.type},
                        key=i.loc + i.type, task=_task_for(ctx, i.loc))
    for t in ctx.tasks:
        if t.spec is None and not any(i.loc.startswith(f"tasks[{t.index}]") for i in ctx.parsed.issues):
            yield r.finding(f"tasks[{t.index}] failed validation", file="manifest.json", key=f"tasks[{t.index}]")


def _task_for(ctx: QCContext, loc: str) -> str | None:
    if loc.startswith("tasks["):
        try:
            return ctx.tasks[int(loc[6:loc.index("]")])].id
        except (ValueError, IndexError):
            return None
    return None


@rule("EF-PKG-003", title="Unsupported manifest schema_version", category="manifest", severity="critical", confidence="confirmed",
      description="schema_version must be one of the supported versions (currently 1.0).",
      remediation="Set schema_version to \"1.0\".")
def schema_version(ctx: QCContext, r: Rule):
    if isinstance(ctx.raw, dict) and ctx.parsed.schema_version not in ("1.0",):
        yield r.finding(f"schema_version is {ctx.parsed.schema_version!r}", file="manifest.json",
                        evidence={"supported": ["1.0"], "found": ctx.parsed.schema_version})


@rule("EF-PKG-004", title="Referenced file is empty", category="completeness", severity="high", confidence="confirmed",
      description="A file declared by a task exists but has no content.",
      remediation="Provide the real content for the file or remove the reference.")
def empty_files(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        for role, p in ctx.task_refs(t):
            n = ctx.ref(p)
            if not n or not ctx.pkg.has(n):
                continue
            data = ctx.pkg.read(n)
            if ctx.pkg.sizes[n] == 0 or (data is not None and not data.strip()):
                yield r.finding(f"{role} '{n}' is empty", file=n, task=t.id, evidence={"role": role, "size": ctx.pkg.sizes[n]},
                                severity="medium" if role == "dependency_file" else None)


@rule("EF-PKG-005", title="Referenced text file is not valid UTF-8", category="structure", severity="medium", confidence="confirmed",
      description="Instructions, code, rubrics and dependency files must be UTF-8 text.",
      remediation="Re-encode the file as UTF-8.")
def not_utf8(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        for role, p in ctx.task_refs(t):
            n = ctx.ref(p)
            if n and ctx.pkg.has(n) and ctx.pkg.read(n) is not None and ctx.pkg.text(n) is None:
                yield r.finding(f"{role} '{n}' is not valid UTF-8", file=n, task=t.id, evidence={"role": role})


HYGIENE = [
    (lambda n, b: b == ".env" or (b.startswith(".env.") and b not in (".env.example", ".env.sample", ".env.template")), "environment file", "high"),
    (lambda n, b: ".git" in n.split("/"), "git metadata", "high"),
    (lambda n, b: b in ("id_rsa", "id_ed25519") or b.endswith((".pem", ".key", ".p12", ".pfx")), "private key / certificate material", "high"),
    (lambda n, b: "__pycache__" in n.split("/") or b.endswith((".pyc", ".pyo")), "Python bytecode cache", "low"),
    (lambda n, b: b in (".DS_Store", "Thumbs.db"), "OS metadata file", "low"),
    (lambda n, b: any(s in n.split("/") for s in ("node_modules", ".venv", "venv")), "vendored environment directory", "low"),
]


@rule("EF-PKG-006", title="Packaging hygiene: files that should not ship", category="structure", severity="medium", confidence="confirmed",
      description="Environment files, VCS metadata, key material and build caches must not be shipped inside a benchmark package.",
      remediation="Remove the file from the archive (and rotate any credential it may have contained).")
def hygiene(ctx: QCContext, r: Rule):
    for n in ctx.pkg.files:
        b = posixpath.basename(n)
        for test, label, sev in HYGIENE:
            if test(n, b):
                yield r.finding(f"'{n}': {label}", file=n, severity=sev, evidence={"kind": label})
                break


BIN_EXT = {".exe", ".dll", ".so", ".dylib", ".bin", ".class", ".jar", ".o", ".a", ".pyd", ".whl", ".zip", ".tar", ".gz", ".tgz", ".7z", ".rar"}
MAGIC = [(b"MZ", "PE executable"), (b"\x7fELF", "ELF executable"), (b"\xca\xfe\xba\xbe", "Mach-O/Java class"), (b"PK\x03\x04", "nested ZIP")]


@rule("EF-PKG-007", title="Opaque binary or nested archive", category="security", severity="medium", confidence="heuristic",
      description="Executables and nested archives cannot be statically reviewed by QC.",
      remediation="Ship source files instead, or justify and review the binary manually before execution.")
def binaries(ctx: QCContext, r: Rule):
    for n in ctx.pkg.files:
        reason = None
        if posixpath.splitext(n)[1].lower() in BIN_EXT:
            reason = "extension"
        elif 0 < ctx.pkg.sizes[n] <= 1024 * 1024:
            head = (ctx.pkg.read(n) or b"")[:4]
            for magic, label in MAGIC:
                if head.startswith(magic):
                    reason = f"magic bytes ({label})"
        if reason:
            yield r.finding(f"'{n}' looks like a binary/archive ({reason}); content was not analysed", file=n, evidence={"detected_by": reason})


@rule("EF-PKG-009", title="Python syntax error", category="structure", severity="high", confidence="confirmed",
      description="A declared Python file does not parse (CPython 3.12 grammar), so it cannot run.",
      remediation="Fix the syntax error.")
def syntax_errors(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        files = task_py(ctx, t, roles=("test", "verifier", "reference_solution"))
        n = ctx.ref(t.spec.reference_solution)
        if n and ctx.pkg.has(n) and n.endswith(".py") and n not in files:
            files.append(n)
        for f in files:
            e = ctx.ast_error(f)
            if isinstance(e, SyntaxError):
                yield r.finding(f"{f}:{e.lineno}: {e.msg}", file=f, task=t.id, evidence={"line": e.lineno, "error": e.msg}, key=f)


@rule("EF-MAN-001", title="Manifest declares no tasks", category="manifest", severity="critical", confidence="confirmed",
      description="A benchmark must contain at least one task.", remediation="Add at least one task to manifest.tasks.")
def no_tasks(ctx: QCContext, r: Rule):
    if isinstance(ctx.raw, dict) and not (isinstance(ctx.raw.get("tasks"), list) and ctx.raw["tasks"]):
        yield r.finding("tasks is missing or empty", file="manifest.json")


@rule("EF-MAN-002", title="Duplicate task identifiers", category="manifest", severity="high", confidence="confirmed",
      description="Task ids must be unique (case-insensitively) within a benchmark.", remediation="Give every task a unique id.")
def duplicate_ids(ctx: QCContext, r: Rule):
    seen: dict[str, list[int]] = {}
    for t in ctx.tasks:
        if t.id:
            seen.setdefault(t.id.lower(), []).append(t.index)
    for k, idx in seen.items():
        if len(idx) > 1:
            yield r.finding(f"task id '{k}' used by tasks[{', '.join(map(str, idx))}]", file="manifest.json",
                            evidence={"id": k, "indexes": idx}, key=k)


@rule("EF-REF-001", title="Referenced file does not exist", category="reference", severity="high", confidence="confirmed",
      description="A path declared in the manifest is not present in the archive.",
      remediation="Add the file at the declared path or correct the path (paths are case-sensitive and relative to the package root).")
def missing_refs(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        for role, p in ctx.task_refs(t):
            n = ctx.ref(p)
            if n is None or ctx.pkg.has(n):
                continue
            ev = {"role": role, "declared": p}
            if (cv := ctx.pkg.case_variant(n)):
                ev["case_variant_present"] = cv
            near = difflib.get_close_matches(n, ctx.pkg.files, n=3, cutoff=0.6)
            if near:
                ev["did_you_mean"] = near
            yield r.finding(f"{role} '{p}' not found in package", file="manifest.json", task=t.id, evidence=ev, key=f"{role}:{p}")


@rule("EF-REF-002", title="Unsafe reference path", category="reference", severity="high", confidence="confirmed",
      description="Manifest paths must be relative, use '/' and stay inside the package root.",
      remediation="Use a package-relative path without '..', drive letters or backslashes.")
def unsafe_refs(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        for role, p in ctx.task_refs(t):
            if ctx.ref(p) is None:
                yield r.finding(f"{role} path {p!r} is absolute or escapes the package", file="manifest.json", task=t.id,
                                evidence={"role": role, "declared": p}, key=f"{role}:{p}")


def _referenced(ctx: QCContext) -> set[str]:
    seen: set[str] = set()
    for t in ctx.valid_tasks:
        for _, p in ctx.task_refs(t):
            if (n := ctx.ref(p)) and ctx.pkg.has(n):
                seen.add(n)
        if t.spec.rubric:
            parsed, _, _ = ctx.rubric(t.spec.rubric)
            for c in (parsed.criteria if parsed else []):
                if (n := ctx.ref(c.verifier_ref)) and ctx.pkg.has(n):
                    seen.add(n)
    # follow local Python imports from referenced files
    changed = True
    while changed:
        changed = False
        for f in [x for x in seen if x.endswith(".py")]:
            tree = ctx.py_ast(f)
            if not tree:
                continue
            import ast
            base = posixpath.dirname(f)
            for node in ast.walk(tree):
                mods = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                    [node.module] if isinstance(node, ast.ImportFrom) and node.module and node.level == 0 else [])
                for m in mods:
                    rel = m.replace(".", "/")
                    for cand in (f"{base}/{rel}.py", f"{base}/{rel}/__init__.py", f"{rel}.py", f"{rel}/__init__.py"):
                        cand = cand.lstrip("/")
                        if ctx.pkg.has(cand) and cand not in seen:
                            seen.add(cand)
                            changed = True
    return seen


@rule("EF-REF-003", title="Files not referenced by any task", category="reference", severity="info", confidence="heuristic",
      description="Files that no task declares (directly, via rubric verifier_ref, or via local imports). May be dead weight or a forgotten reference.",
      remediation="Reference the files from the manifest or remove them.")
def unreferenced(ctx: QCContext, r: Rule):
    if not ctx.valid_tasks:
        return
    ref = _referenced(ctx)
    ignore = ("manifest.json",)
    orphans = [n for n in ctx.pkg.files if n not in ref and n not in ignore
               and not n.lower().endswith(".md") and posixpath.basename(n).lower() not in ("license", "notice", "__init__.py", "conftest.py")]
    if orphans:
        yield r.finding(f"{len(orphans)} file(s) are not referenced by any task", evidence={"files": orphans[:50], "total": len(orphans)})
