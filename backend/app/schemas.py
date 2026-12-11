import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models import RunKind


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TaskCreate(BaseModel):
    slug: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    title: str = Field(min_length=1, max_length=300)
    instructions: str = ""
    environment: dict[str, Any] = {}


class TaskOut(ORM):
    id: uuid.UUID
    benchmark_id: uuid.UUID
    version_id: uuid.UUID | None
    slug: str
    title: str
    instructions: str
    environment: dict[str, Any]
    created_at: datetime


class BenchmarkCreate(BaseModel):
    """Phase 1 JSON creation (no package). Kept for backward compatibility; use POST /packages for real ingestion."""
    name: str = Field(min_length=1, max_length=200)
    version: str = Field(default="0.1.0", max_length=50)
    description: str = ""
    source: str = Field(default="synthetic", pattern=r"^(synthetic|open_source|upload)$")
    config: dict[str, Any] = {}
    tasks: list[TaskCreate] = []


class VersionOut(ORM):
    id: uuid.UUID
    benchmark_id: uuid.UUID
    version: str
    sha256: str
    size_bytes: int
    uncompressed_bytes: int
    file_count: int
    task_count: int
    original_filename: str
    schema_version: str | None
    verdict: str | None  # static QC verdict
    runtime_verdict: str | None = None  # PASS | FAIL | INCONCLUSIVE from sandboxed oracle validation
    created_at: datetime
    latest_run_id: uuid.UUID | None = None
    latest_run_status: str | None = None
    latest_runtime_run_id: uuid.UUID | None = None
    latest_runtime_run_status: str | None = None
    executable: bool = False
    execution_block_reason: str | None = None


class BenchmarkOut(ORM):
    id: uuid.UUID
    slug: str | None = None
    name: str
    version: str
    description: str
    source: str
    verdict: str | None
    runtime_verdict: str | None = None
    created_at: datetime
    task_count: int = 0
    run_count: int = 0
    version_count: int = 0


class BenchmarkDetail(BenchmarkOut):
    versions: list[VersionOut] = []


class RunCreate(BaseModel):
    version_id: uuid.UUID | None = None
    benchmark_id: uuid.UUID | None = None  # Phase 1 compatibility: resolves to the latest version
    kind: RunKind = RunKind.qc
    model_provider: str | None = None
    model_name: str | None = None


class RunOut(ORM):
    id: uuid.UUID
    benchmark_id: uuid.UUID
    version_id: uuid.UUID | None
    kind: str
    status: str
    verdict: str | None
    ruleset_version: str | None
    attempts: int
    error: str | None
    progress_total: int
    progress_done: int
    model_provider: str | None
    model_name: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    summary: dict[str, Any]
    benchmark_name: str | None = None
    version_label: str | None = None


class FindingOut(ORM):
    id: uuid.UUID
    run_id: uuid.UUID
    task_slug: str | None
    rule_id: str
    category: str
    severity: str
    confidence: str
    title: str
    message: str
    file_path: str | None
    evidence: dict[str, Any]
    remediation: str
    fingerprint: str
    created_at: datetime


class FindingPage(BaseModel):
    total: int
    items: list[FindingOut]


class UploadResult(BaseModel):
    benchmark: BenchmarkOut
    version: VersionOut
    run: RunOut | None
    deduplicated: bool
    enqueued: bool


class CountItem(BaseModel):
    key: str
    count: int


class Overview(BaseModel):
    benchmarks: int
    versions: int
    tasks: int
    runs: int
    findings: int
    execution_results: int
    runs_by_status: list[CountItem]
    findings_by_severity: list[CountItem]
    findings_by_category: list[CountItem]
    findings_by_confidence: list[CountItem]
    verdicts: list[CountItem]  # latest completed QC verdict per version
    top_rules: list[CountItem]
    recent_runs: list[RunOut]
    runtime_verdicts: list[CountItem] = []
    job_outcomes: list[CountItem] = []
