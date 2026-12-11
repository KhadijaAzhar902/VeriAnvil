import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

JsonType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RunStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"


class RunKind(str, enum.Enum):
    qc = "qc"
    oracle = "oracle"
    model_eval = "model_eval"
    regression = "regression"


class Severity(str, enum.Enum):
    info = "info"
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class FindingCategory(str, enum.Enum):
    structural = "structural"
    dependency = "dependency"
    rubric = "rubric"
    requirement_inconsistency = "requirement_inconsistency"
    verifier = "verifier"
    packaging = "packaging"
    infrastructure = "infrastructure"
    model_failure = "model_failure"
    reward_hacking = "reward_hacking"


class Verdict(str, enum.Enum):
    go = "GO"
    no_go = "NO-GO"
    review = "REVIEW"


class _Mixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Benchmark(_Mixin, Base):
    __tablename__ = "benchmarks"

    name: Mapped[str] = mapped_column(String(200), index=True)
    version: Mapped[str] = mapped_column(String(50), default="0.1.0")
    description: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(50), default="synthetic")  # synthetic | open_source | upload
    package_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    config: Mapped[dict] = mapped_column(JsonType, default=dict)
    verdict: Mapped[str | None] = mapped_column(String(10), nullable=True)

    tasks: Mapped[list["Task"]] = relationship(back_populates="benchmark", cascade="all, delete-orphan")
    runs: Mapped[list["EvaluationRun"]] = relationship(back_populates="benchmark", cascade="all, delete-orphan")


class Task(_Mixin, Base):
    __tablename__ = "tasks"

    benchmark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmarks.id", ondelete="CASCADE"), index=True)
    slug: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(300))
    instructions: Mapped[str] = mapped_column(Text, default="")
    reference_solution_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    test_suite_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    environment: Mapped[dict] = mapped_column(JsonType, default=dict)  # image, timeouts, limits

    benchmark: Mapped[Benchmark] = relationship(back_populates="tasks")
    rubrics: Mapped[list["Rubric"]] = relationship(back_populates="task", cascade="all, delete-orphan")


class Rubric(_Mixin, Base):
    __tablename__ = "rubrics"

    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    criteria: Mapped[list] = mapped_column(JsonType, default=list)
    max_score: Mapped[float] = mapped_column(Float, default=1.0)

    task: Mapped[Task] = relationship(back_populates="rubrics")


class EvaluationRun(_Mixin, Base):
    __tablename__ = "evaluation_runs"

    benchmark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmarks.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default=RunKind.qc.value)
    status: Mapped[str] = mapped_column(String(20), default=RunStatus.queued.value, index=True)
    model_provider: Mapped[str | None] = mapped_column(String(100), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary: Mapped[dict] = mapped_column(JsonType, default=dict)

    benchmark: Mapped[Benchmark] = relationship(back_populates="runs")
    findings: Mapped[list["Finding"]] = relationship(back_populates="run", cascade="all, delete-orphan")
    results: Mapped[list["ExecutionResult"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class Finding(_Mixin, Base):
    __tablename__ = "findings"

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)
    category: Mapped[str] = mapped_column(String(40), index=True)
    severity: Mapped[str] = mapped_column(String(10), index=True)
    code: Mapped[str] = mapped_column(String(60))
    message: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict] = mapped_column(JsonType, default=dict)

    run: Mapped[EvaluationRun] = relationship(back_populates="findings")


class ExecutionResult(_Mixin, Base):
    __tablename__ = "execution_results"

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    phase: Mapped[str] = mapped_column(String(20), default="verify")  # oracle | model | verify
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    passed: Mapped[bool | None] = mapped_column(nullable=True)
    timed_out: Mapped[bool] = mapped_column(default=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    peak_memory_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    stdout_tail: Mapped[str] = mapped_column(Text, default="")
    stderr_tail: Mapped[str] = mapped_column(Text, default="")

    run: Mapped[EvaluationRun] = relationship(back_populates="results")


__all__ = [
    "Base", "Benchmark", "Task", "Rubric", "EvaluationRun", "Finding", "ExecutionResult",
    "RunStatus", "RunKind", "Severity", "FindingCategory", "Verdict",
]
