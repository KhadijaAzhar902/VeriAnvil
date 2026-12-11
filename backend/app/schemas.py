import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models import RunKind, RunStatus, Severity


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
    slug: str
    title: str
    instructions: str
    environment: dict[str, Any]
    created_at: datetime


class BenchmarkCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    version: str = Field(default="0.1.0", max_length=50)
    description: str = ""
    source: str = Field(default="synthetic", pattern=r"^(synthetic|open_source|upload)$")
    config: dict[str, Any] = {}
    tasks: list[TaskCreate] = []


class BenchmarkOut(ORM):
    id: uuid.UUID
    name: str
    version: str
    description: str
    source: str
    verdict: str | None
    created_at: datetime
    task_count: int = 0
    run_count: int = 0


class RunCreate(BaseModel):
    benchmark_id: uuid.UUID
    kind: RunKind = RunKind.qc
    model_provider: str | None = None
    model_name: str | None = None


class RunOut(ORM):
    id: uuid.UUID
    benchmark_id: uuid.UUID
    kind: str
    status: str
    model_provider: str | None
    model_name: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    summary: dict[str, Any]


class FindingOut(ORM):
    id: uuid.UUID
    run_id: uuid.UUID
    task_id: uuid.UUID | None
    category: str
    severity: str
    code: str
    message: str
    created_at: datetime


class CountItem(BaseModel):
    key: str
    count: int


class Overview(BaseModel):
    benchmarks: int
    tasks: int
    runs: int
    findings: int
    execution_results: int
    runs_by_status: list[CountItem]
    findings_by_severity: list[CountItem]
    findings_by_category: list[CountItem]
    recent_runs: list[RunOut]


__all__ = ["RunStatus", "Severity"]
