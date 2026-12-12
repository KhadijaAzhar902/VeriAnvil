"""Read-only importer for Harbor-layout task directories (instruction.md, task.toml, environment/, solution/, tests/).

Nothing is executed or interpreted by a shell: solve.sh and test.sh are only pattern-matched. Anything the importer
cannot map is listed in `blockers` (cannot be audited at runtime) or `unmapped` (ignored, and said so).

Supported subset: a single Python solution file written by solve.sh (a `cp` of a sibling file, or a quoted heredoc)
to /app/<name>.py, verified by pytest files under tests/.
"""
from __future__ import annotations

import ast
import hashlib
import json
import posixpath
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

MAX_FILE = 512 * 1024

_CP = re.compile(r'^\s*cp\s+"?(?:\$\(dirname\s+"?\$(?:0|\{BASH_SOURCE\[0\]\})"?\)|/solution)/([\w.-]+\.py)"?\s+/app/([\w.-]+\.py)\s*$', re.M)
_HEREDOC = re.compile(r"^\s*cat\s*>\s*/app/([\w.-]+\.py)\s*<<-?\s*(['\"])(\w+)\2\s*\n(.*?)^\3\s*$", re.M | re.S)


@dataclass
class AuditTask:
    name: str
    root: Path
    instruction: str = ""
    solution_name: str = ""  # file name the solution has inside /app
    solution: str = ""
    tests: dict[str, str] = field(default_factory=dict)  # tests/<file> -> source
    support: dict[str, bytes] = field(default_factory=dict)
    timeout_s: int = 60
    memory_mb: int = 512
    cpus: float = 1.0
    probes: list[list] = field(default_factory=list)
    requirements: list[dict] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    unmapped: list[str] = field(default_factory=list)

    @property
    def runnable(self) -> bool:
        return not self.blockers


def tree_sha256(root: Path) -> str:
    """Hash of every file (relative path + bytes). Any edit to a task revokes its execution trust."""
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            data = p.read_bytes()
            h.update(f"{p.relative_to(root).as_posix()}\0{len(data)}\0".encode())
            h.update(data)
    return h.hexdigest()


def _read(p: Path) -> str | None:
    if not p.is_file() or p.is_symlink() or p.stat().st_size > MAX_FILE:
        return None
    try:
        return p.read_text("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        return None


def _solution(t: AuditTask) -> None:
    script = _read(t.root / "solution" / "solve.sh")
    if script is None:
        t.blockers.append("no readable solution/solve.sh")
        return
    cps, docs = _CP.findall(script), _HEREDOC.findall(script)
    rest = _HEREDOC.sub("", _CP.sub("", script))
    other = [ln for ln in rest.splitlines()
             if ln.strip() and not ln.strip().startswith("#") and not re.fullmatch(r"\s*(set -\w+( \w+)?|mkdir -p /app/?|cd /app)\s*", ln)]
    if len(cps) + len(docs) != 1 or other:
        t.blockers.append("solve.sh is not a single Python file write (arbitrary shell solutions are not supported)")
        return
    if cps:
        src, t.solution_name = cps[0]
        body = _read(t.root / "solution" / src)
    else:
        t.solution_name, body = docs[0][0], docs[0][3]
    if body is None:
        t.blockers.append("solution file referenced by solve.sh is missing or unreadable")
        return
    try:
        ast.parse(body)
    except (SyntaxError, ValueError):
        t.blockers.append("solution is not parseable Python")
        return
    t.solution = body


def load_task(root: Path) -> AuditTask:
    root = Path(root)
    t = AuditTask(name=root.name, root=root)
    instruction = _read(root / "instruction.md")
    if instruction is None:
        t.blockers.append("no readable instruction.md")
    t.instruction = instruction or ""
    toml_text = _read(root / "task.toml")
    if toml_text is None:
        t.blockers.append("no readable task.toml")
    else:
        try:
            cfg = tomllib.loads(toml_text)
        except tomllib.TOMLDecodeError as e:
            t.blockers.append(f"task.toml does not parse: {e}")
            cfg = {}
        env, ver = cfg.get("environment") or {}, cfg.get("verifier") or {}
        t.timeout_s = max(1, min(int(ver.get("timeout_sec", 60)), 120))
        t.memory_mb = max(64, min(int(env.get("memory_mb", 512)), 1024))
        t.cpus = max(0.25, min(float(env.get("cpus", 1)), 2.0))
        t.unmapped += [f"task.toml [{k}]" for k in cfg if k not in ("schema_version", "version", "task", "metadata", "verifier", "environment", "agent")]
        t.unmapped += [f"task.toml environment.{k}" for k in env if k not in ("cpus", "memory_mb", "build_timeout_sec")]
    if (root / "environment").is_dir():
        t.unmapped.append("environment/ (not built; tasks run in EvalForge's fixed offline pytest image)")
    if (root / "steps").is_dir():
        t.blockers.append("multi-step tasks are not supported")
    _solution(t)

    test_sh = _read(root / "tests" / "test.sh")
    if test_sh is None or "pytest" not in test_sh:
        t.blockers.append("tests/test.sh does not invoke pytest")
    for p in sorted((root / "tests").glob("*")):
        if p.is_file() and not p.is_symlink() and p.name != "test.sh":
            if re.fullmatch(r"(test_[\w-]+|[\w-]+_test)\.py", p.name):
                src = _read(p)
                if src is not None:
                    t.tests[f"tests/{p.name}"] = src
            elif p.stat().st_size <= MAX_FILE:
                t.support[f"tests/{p.name}"] = p.read_bytes()
    if not t.tests:
        t.blockers.append("no pytest files under tests/")
    if any("/tests/" in s or "/app/" in s for s in t.tests.values()):
        t.blockers.append("tests use absolute container paths (/app, /tests) that this runner does not reproduce")

    side = _read(root / "audit.json")  # optional EvalForge sidecar
    if side:
        data = json.loads(side)
        t.probes, t.requirements = data.get("probes", []), data.get("requirements", [])
    return t


def to_evalforge_package(tasks: list[AuditTask]) -> tuple[dict, dict[str, bytes]]:
    """Map imported tasks onto the EvalForge manifest so the existing static QC rules can run unchanged."""
    files: dict[str, bytes] = {}
    out = []
    for t in tasks:
        base = f"tasks/{t.name}"
        files[f"{base}/instructions.md"] = t.instruction.encode()
        files[f"{base}/{t.solution_name}"] = t.solution.encode()
        tests = []
        for rel, src in t.tests.items():
            files[f"{base}/{rel}"] = src.encode()
            tests.append(f"{base}/{rel}")
        out.append({"id": t.name, "title": t.name, "instructions": f"{base}/instructions.md",
                    "reference_solution": posixpath.join(base, t.solution_name), "tests": tests,
                    "verifier": {"type": "pytest", "timeout_s": t.timeout_s}, "requirements": t.requirements})
    manifest = {"schema_version": "1.0",
                "benchmark": {"id": "imported-harbor", "name": "Imported Harbor tasks", "version": "1.0.0", "license": "CC0-1.0"},
                "defaults": {"environment": {"image": "python:3.12.7-slim", "timeout_s": 120, "memory_mb": 512, "cpus": 1, "network": "none"}},
                "tasks": out}
    files["manifest.json"] = json.dumps(manifest, indent=1).encode()
    return manifest, files
