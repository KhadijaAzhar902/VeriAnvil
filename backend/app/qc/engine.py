"""Rule registry, execution context and the engine loop."""
from __future__ import annotations

import ast
import hashlib
import logging
import posixpath
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from app.ingest.archive import normalize_ref
from app.ingest.manifest import (
    LenientManifest, RubricSpec, TaskSpec, effective_environment, parse_manifest_lenient,
)
from app.ingest.package import PackageView

log = logging.getLogger(__name__)
SEVERITIES = ("info", "low", "medium", "high", "critical")


@dataclass
class FindingDraft:
    rule_id: str
    category: str
    severity: str
    confidence: str
    title: str
    message: str
    remediation: str
    file: str | None = None
    task: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)
    key: str = ""

    @property
    def fingerprint(self) -> str:
        raw = "|".join([self.rule_id, self.task or "", self.file or "", self.key or self.message])
        return hashlib.sha256(raw.encode()).hexdigest()


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    category: str
    severity: str  # default severity
    confidence: str  # "confirmed" | "heuristic"
    description: str
    remediation: str
    fn: Callable[["QCContext", "Rule"], Iterable[FindingDraft]]
    version: int = 1

    def finding(self, message: str, *, file: str | None = None, task: str | None = None, evidence: dict | None = None,
                severity: str | None = None, key: str = "", remediation: str | None = None) -> FindingDraft:
        sev = severity or self.severity
        if self.confidence == "heuristic" and sev == "critical":
            sev = "high"  # heuristics can never be critical
        return FindingDraft(self.id, self.category, sev, self.confidence, self.title, message,
                            remediation or self.remediation, file, task, evidence or {}, key)

    def meta(self) -> dict:
        return {"id": self.id, "title": self.title, "category": self.category, "severity": self.severity,
                "confidence": self.confidence, "description": self.description, "remediation": self.remediation,
                "version": self.version}


REGISTRY: dict[str, Rule] = {}


def rule(id: str, *, title: str, category: str, severity: str, confidence: str, description: str,
         remediation: str, version: int = 1):
    assert severity in SEVERITIES and confidence in ("confirmed", "heuristic")

    def deco(fn):
        if id in REGISTRY:
            raise ValueError(f"duplicate rule id {id}")
        REGISTRY[id] = Rule(id, title, category, severity, confidence, description, remediation, fn, version)
        return fn

    return deco


def ruleset_version() -> str:
    import app.qc.rules  # noqa: F401  (registers rules)
    digest = hashlib.sha256("|".join(f"{r.id}:{r.version}" for r in sorted(REGISTRY.values(), key=lambda r: r.id)).encode())
    return f"qc-1.{digest.hexdigest()[:8]}"


@dataclass
class TaskCtx:
    index: int
    raw: dict
    spec: TaskSpec | None

    @property
    def id(self) -> str | None:
        v = self.raw.get("id")
        return v if isinstance(v, str) else None

    @property
    def label(self) -> str:
        return self.id or f"tasks[{self.index}]"


class QCContext:
    def __init__(self, pkg: PackageView, raw_manifest: Any):
        self.pkg = pkg
        self.raw = raw_manifest
        self.parsed: LenientManifest = parse_manifest_lenient(raw_manifest)
        self.tasks = [TaskCtx(i, r, t) for i, r, t in self.parsed.tasks]
        self._ast: dict[str, ast.AST | Exception] = {}
        self._rubric: dict[str, tuple[RubricSpec | None, Any, str | None]] = {}

    @property
    def valid_tasks(self) -> list[TaskCtx]:
        return [t for t in self.tasks if t.spec is not None]

    def env(self, t: TaskCtx) -> dict:
        return effective_environment(t.spec, self.parsed.defaults)

    def ref(self, path: str | None) -> str | None:
        return normalize_ref(path) if path else None

    def task_refs(self, t: TaskCtx) -> list[tuple[str, str]]:
        """(role, declared path) for every file the task declares."""
        s = t.spec
        out = [("instructions", s.instructions)]
        if s.reference_solution:
            out.append(("reference_solution", s.reference_solution))
        out += [("test", p) for p in s.tests]
        if s.verifier and s.verifier.entrypoint:
            out.append(("verifier", s.verifier.entrypoint))
        if s.rubric:
            out.append(("rubric", s.rubric))
        out += [("dependency_file", p) for p in s.dependencies.files]
        out += [("negative_control", c.path) for c in s.negative_controls]
        return out

    def py_ast(self, path: str) -> ast.AST | None:
        if path not in self._ast:
            src = self.pkg.text(path)
            try:
                self._ast[path] = ast.parse(src) if src is not None else Exception("unreadable")
            except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
                self._ast[path] = exc
        v = self._ast[path]
        return v if isinstance(v, ast.AST) else None

    def ast_error(self, path: str) -> Exception | None:
        self.py_ast(path)
        v = self._ast.get(path)
        return v if isinstance(v, (SyntaxError, ValueError, RecursionError, MemoryError)) else None

    def rubric(self, path: str) -> tuple[RubricSpec | None, Any, str | None]:
        """(parsed, raw_json, error_kind) with error_kind in {None,'missing','json','schema'}."""
        import json

        from pydantic import ValidationError
        if path in self._rubric:
            return self._rubric[path]
        p = self.ref(path)
        text = self.pkg.text(p) if p else None
        if text is None:
            res = (None, None, "missing")
        else:
            try:
                raw = json.loads(text)
            except (json.JSONDecodeError, RecursionError):
                res = (None, None, "json")
            else:
                try:
                    res = (RubricSpec.model_validate(raw), raw, None)
                except ValidationError as exc:
                    res = (None, raw, "schema:" + "; ".join(
                        f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors()[:8]))
        self._rubric[path] = res
        return res


def _import_rules() -> None:
    import app.qc.rules  # noqa: F401


def run_rules(ctx: QCContext, on_progress: Callable[[int, int], None] | None = None) -> tuple[list[FindingDraft], list[dict]]:
    """Run every rule. A crashing rule never aborts the run: it is recorded and surfaced as EF-ENG-001."""
    _import_rules()
    rules = sorted(REGISTRY.values(), key=lambda r: r.id)
    findings: dict[str, FindingDraft] = {}
    errors: list[dict] = []
    for i, r in enumerate(rules, 1):
        try:
            for f in r.fn(ctx, r):
                findings.setdefault(f.fingerprint, f)
        except Exception as exc:  # noqa: BLE001
            log.exception("rule %s crashed", r.id)
            errors.append({"rule_id": r.id, "error": f"{type(exc).__name__}: {exc}"[:500]})
        if on_progress:
            on_progress(i, len(rules))
    for e in errors:
        f = REGISTRY["EF-ENG-001"].finding(f"rule {e['rule_id']} crashed: {e['error']}", evidence=e, key=e["rule_id"])
        findings.setdefault(f.fingerprint, f)
    for p in ctx.pkg.skipped_large:
        f = REGISTRY["EF-ENG-002"].finding(f"'{p}' exceeds the 1 MiB analysis limit and was skipped", file=p, key=p,
                                           evidence={"size": ctx.pkg.sizes[p]})
        findings.setdefault(f.fingerprint, f)
    ordered = sorted(findings.values(), key=lambda f: (-SEVERITIES.index(f.severity), f.rule_id, f.task or "", f.file or "", f.key))
    return ordered, errors


def py_files(paths: Iterable[str]) -> list[str]:
    return [p for p in paths if posixpath.splitext(p)[1] == ".py"]
