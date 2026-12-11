"""Benchmark package manifest, schema version 1.0 (documented in docs/MANIFEST.md)."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

SUPPORTED_SCHEMA_VERSIONS = ("1.0",)
MANIFEST_PATH = "manifest.json"
SLUG = r"^[a-z0-9][a-z0-9._-]{0,99}$"
SEMVER = r"^\d+\.\d+\.\d+([-+][0-9A-Za-z.-]+)?$"


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Requirement(_M):
    id: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,40}$")
    text: str = Field(min_length=1, max_length=2000)


class Dependencies(_M):
    python: list[str] = []  # PEP 508 specifiers; exact pins ("pkg==1.2.3") are required by policy
    system: list[str] = []
    files: list[str] = []  # e.g. requirements.txt inside the package


class Environment(_M):
    image: str | None = Field(default=None, max_length=300)
    timeout_s: int | None = Field(default=None, ge=1, le=3600)
    memory_mb: int | None = Field(default=None, ge=16, le=16384)
    cpus: float | None = Field(default=None, gt=0, le=16)
    network: Literal["none", "allowlist"] | None = None
    network_allowlist: list[str] = []


class Verifier(_M):
    type: Literal["pytest", "script", "exact_match"] = "pytest"
    entrypoint: str | None = Field(default=None, max_length=300)
    command: str | None = Field(default=None, max_length=1000)
    timeout_s: int | None = Field(default=None, ge=1, le=3600)


class NegativeControl(_M):
    """A known-incorrect variant of the reference solution. `path` REPLACES the reference solution file in the sandbox.
    `expected_failures` are substrings of pytest node ids that must fail for the control to count as correctly rejected."""
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,59}$")
    path: str = Field(max_length=300)
    description: str = Field(default="", max_length=1000)
    expected_failures: list[str] = []


class TaskSpec(_M):
    id: str = Field(pattern=SLUG)
    title: str = Field(min_length=1, max_length=300)
    difficulty: Literal["easy", "medium", "hard"] | None = None
    tags: list[str] = []
    instructions: str = Field(min_length=1, max_length=300)  # path to instructions file
    reference_solution: str | None = Field(default=None, max_length=300)
    tests: list[str] = []
    verifier: Verifier | None = None
    rubric: str | None = Field(default=None, max_length=300)
    dependencies: Dependencies = Dependencies()
    environment: Environment | None = None
    requirements: list[Requirement] = []
    negative_controls: list[NegativeControl] = []


class BenchmarkMeta(_M):
    id: str = Field(pattern=SLUG)
    name: str = Field(min_length=1, max_length=200)
    version: str = Field(pattern=SEMVER)
    description: str = Field(default="", max_length=5000)
    license: str | None = Field(default=None, max_length=100)
    authors: list[str] = []


class Defaults(_M):
    environment: Environment | None = None


class Manifest(_M):
    schema_version: Literal["1.0"]
    benchmark: BenchmarkMeta
    defaults: Defaults = Defaults()
    tasks: list[TaskSpec] = Field(min_length=1)


# --- rubric (separate JSON file per task) ---------------------------------------------------------
class Criterion(_M):
    id: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=2000)
    weight: float  # semantic constraints (positive, sum to 1) are QC rules so they yield specific findings
    kind: Literal["automated", "manual"] = "automated"
    verifier_ref: str | None = Field(default=None, max_length=300)


class RubricSpec(_M):
    name: str = Field(min_length=1, max_length=200)
    max_score: float = Field(default=1.0, gt=0)
    criteria: list[Criterion]


class ParseIssue(BaseModel):
    loc: str
    message: str
    type: str


def _issues(exc: ValidationError, prefix: str = "") -> list[ParseIssue]:
    out = []
    for e in exc.errors():
        loc = prefix + "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in e["loc"])
        out.append(ParseIssue(loc=loc.lstrip("."), message=e["msg"], type=e["type"]))
    return out


class LenientManifest(BaseModel):
    """Result of tolerant parsing: valid tasks are analysed even when other parts of the manifest are broken."""
    schema_version: Any = None
    benchmark: BenchmarkMeta | None = None
    defaults: Defaults = Defaults()
    tasks: list[tuple[int, dict, TaskSpec | None]] = []  # (index, raw, parsed-or-None)
    issues: list[ParseIssue] = []
    top_level_ok: bool = True

    model_config = ConfigDict(arbitrary_types_allowed=True)


def parse_manifest_lenient(raw: Any) -> LenientManifest:
    res = LenientManifest()
    if not isinstance(raw, dict):
        res.issues.append(ParseIssue(loc="$", message="manifest must be a JSON object", type="type_error"))
        res.top_level_ok = False
        return res
    res.schema_version = raw.get("schema_version")
    if res.schema_version not in SUPPORTED_SCHEMA_VERSIONS:
        res.top_level_ok = False
    extra = set(raw) - {"schema_version", "benchmark", "defaults", "tasks"}
    for k in sorted(extra):
        res.issues.append(ParseIssue(loc=k, message="unknown top-level field", type="extra_forbidden"))
    try:
        res.benchmark = BenchmarkMeta.model_validate(raw.get("benchmark"))
    except ValidationError as e:
        res.issues += _issues(e, "benchmark")
    try:
        res.defaults = Defaults.model_validate(raw.get("defaults", {}))
    except ValidationError as e:
        res.issues += _issues(e, "defaults")
    tasks = raw.get("tasks")
    if not isinstance(tasks, list):
        if "tasks" in raw:
            res.issues.append(ParseIssue(loc="tasks", message="tasks must be a list", type="list_type"))
    else:
        for i, t in enumerate(tasks):
            if not isinstance(t, dict):
                res.issues.append(ParseIssue(loc=f"tasks[{i}]", message="task must be an object", type="dict_type"))
                res.tasks.append((i, {}, None))
                continue
            try:
                res.tasks.append((i, t, TaskSpec.model_validate(t)))
            except ValidationError as e:
                res.issues += _issues(e, f"tasks[{i}]")
                res.tasks.append((i, t, None))
    if res.issues:
        res.top_level_ok = False
    return res


def effective_environment(task: TaskSpec, defaults: Defaults) -> dict[str, Any]:
    base = (defaults.environment.model_dump(exclude_none=True) if defaults.environment else {})
    over = (task.environment.model_dump(exclude_none=True) if task.environment else {})
    merged = {**base, **{k: v for k, v in over.items() if v not in ([], None)}}
    merged.setdefault("timeout_s", 60)
    merged.setdefault("network", "none")
    return merged


def manifest_json_schema() -> dict:
    return Manifest.model_json_schema()
