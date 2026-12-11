import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON, BigInteger, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

JsonType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RunStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    completed = "completed"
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


SEVERITY_ORDER = {s.value: i for i, s in enumerate(Severity)}


class Confidence(str, enum.Enum):
    confirmed = "confirmed"  # deterministic defect: the stated condition is objectively present
    heuristic = "heuristic"  # pattern-based warning: needs human judgement


class FindingCategory(str, enum.Enum):
    runtime = "runtime"
    infrastructure = "infrastructure"
    structure = "structure"
    manifest = "manifest"
    reference = "reference"
    completeness = "completeness"
    rubric = "rubric"
    dependency = "dependency"
    configuration = "configuration"
    consistency = "consistency"
    coverage = "coverage"
    verifier = "verifier"
    security = "security"
    engine = "engine"


class Verdict(str, enum.Enum):
    go = "GO"
    no_go = "NO-GO"
    review = "REVIEW"


class _Mixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Benchmark(_Mixin, Base):
    """Logical benchmark (stable identity = manifest `benchmark.id`). Immutable content lives in versions."""

    __tablename__ = "benchmarks"

    slug: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    version: Mapped[str] = mapped_column(String(50), default="0.1.0")  # latest uploaded version
    description: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(50), default="synthetic")  # synthetic | open_source | upload
    package_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)  # latest version checksum
    config: Mapped[dict] = mapped_column(JsonType, default=dict)
    verdict: Mapped[str | None] = mapped_column(String(10), nullable=True)  # verdict of latest QC'd version
    runtime_verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)  # PASS | FAIL | INCONCLUSIVE (latest version)

    versions: Mapped[list["BenchmarkVersion"]] = relationship(
        back_populates="benchmark", cascade="all, delete-orphan", order_by="BenchmarkVersion.created_at.desc()"
    )
    tasks: Mapped[list["Task"]] = relationship(back_populates="benchmark", cascade="all, delete-orphan")
    runs: Mapped[list["EvaluationRun"]] = relationship(back_populates="benchmark", cascade="all, delete-orphan")


class BenchmarkVersion(_Mixin, Base):
    """One immutable uploaded package."""

    __tablename__ = "benchmark_versions"
    __table_args__ = (
        UniqueConstraint("benchmark_id", "version", name="uq_version_per_benchmark"),
        UniqueConstraint("benchmark_id", "sha256", name="uq_sha_per_benchmark"),
    )

    benchmark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmarks.id", ondelete="CASCADE"), index=True)
    version: Mapped[str] = mapped_column(String(50))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    uncompressed_bytes: Mapped[int] = mapped_column(BigInteger)
    file_count: Mapped[int] = mapped_column(Integer)
    task_count: Mapped[int] = mapped_column(Integer, default=0)
    original_filename: Mapped[str] = mapped_column(String(255), default="")
    storage_key: Mapped[str] = mapped_column(String(100))
    schema_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    manifest: Mapped[dict] = mapped_column(JsonType, default=dict)
    verdict: Mapped[str | None] = mapped_column(String(10), nullable=True)  # static QC verdict
    runtime_verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)  # runtime validation result

    benchmark: Mapped[Benchmark] = relationship(back_populates="versions")
    tasks: Mapped[list["Task"]] = relationship(back_populates="version", cascade="all, delete-orphan")


class Task(_Mixin, Base):
    __tablename__ = "tasks"

    benchmark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmarks.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("benchmark_versions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    slug: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(300))
    instructions: Mapped[str] = mapped_column(Text, default="")
    reference_solution_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    test_suite_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    environment: Mapped[dict] = mapped_column(JsonType, default=dict)  # image, timeouts, limits
    spec: Mapped[dict] = mapped_column(JsonType, default=dict)  # raw manifest entry

    benchmark: Mapped[Benchmark] = relationship(back_populates="tasks")
    version: Mapped[BenchmarkVersion | None] = relationship(back_populates="tasks")
    rubrics: Mapped[list["Rubric"]] = relationship(back_populates="task", cascade="all, delete-orphan")


class Rubric(_Mixin, Base):
    __tablename__ = "rubrics"

    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    criteria: Mapped[list] = mapped_column(JsonType, default=list)
    max_score: Mapped[float] = mapped_column(Float, default=1.0)
    source_path: Mapped[str | None] = mapped_column(String(500), nullable=True)

    task: Mapped[Task] = relationship(back_populates="rubrics")


class EvaluationRun(_Mixin, Base):
    __tablename__ = "evaluation_runs"
    __table_args__ = (
        # Idempotency: at most one queued/running/completed QC run per (version, ruleset). Failed runs may be retried.
        Index(
            "uq_active_runtime_run", "version_id", unique=True,
            postgresql_where=text("kind = 'oracle' AND status IN ('queued','running')"),
            sqlite_where=text("kind = 'oracle' AND status IN ('queued','running')"),
        ),
        Index(
            "uq_active_qc_run", "version_id", "ruleset_version", unique=True,
            postgresql_where=text("kind = 'qc' AND status IN ('queued','running','completed')"),
            sqlite_where=text("kind = 'qc' AND status IN ('queued','running','completed')"),
        ),
    )

    benchmark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmarks.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("benchmark_versions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(20), default=RunKind.qc.value)
    status: Mapped[str] = mapped_column(String(20), default=RunStatus.queued.value, index=True)
    verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    config: Mapped[dict] = mapped_column(JsonType, default=dict)
    ruleset_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    progress_total: Mapped[int] = mapped_column(Integer, default=0)
    progress_done: Mapped[int] = mapped_column(Integer, default=0)
    model_provider: Mapped[str | None] = mapped_column(String(100), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary: Mapped[dict] = mapped_column(JsonType, default=dict)

    benchmark: Mapped[Benchmark] = relationship(back_populates="runs")
    version: Mapped[BenchmarkVersion | None] = relationship()
    findings: Mapped[list["Finding"]] = relationship(back_populates="run", cascade="all, delete-orphan")
    results: Mapped[list["ExecutionResult"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class Finding(_Mixin, Base):
    __tablename__ = "findings"
    __table_args__ = (UniqueConstraint("run_id", "fingerprint", name="uq_finding_fingerprint_per_run"),)

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)
    task_slug: Mapped[str | None] = mapped_column(String(120), nullable=True)
    rule_id: Mapped[str] = mapped_column(String(40), index=True)
    category: Mapped[str] = mapped_column(String(40), index=True)
    severity: Mapped[str] = mapped_column(String(10), index=True)
    confidence: Mapped[str] = mapped_column(String(12), default=Confidence.confirmed.value, index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    message: Mapped[str] = mapped_column(Text)
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    evidence: Mapped[dict] = mapped_column(JsonType, default=dict)
    remediation: Mapped[str] = mapped_column(Text, default="")
    fingerprint: Mapped[str] = mapped_column(String(64))  # stable across runs/versions: rule+task+file+key evidence

    run: Mapped[EvaluationRun] = relationship(back_populates="findings")


class ExecutionResult(_Mixin, Base):
    """One sandbox job (task x subject x repeat) and its structured result. Phase 1 table, extended in Phase 3."""

    __tablename__ = "execution_results"
    __table_args__ = (
        UniqueConstraint("run_id", "task_id", "phase", "control_id", "repeat_index", name="uq_job_identity"),
    )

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
    task_slug: Mapped[str] = mapped_column(String(120), default="")
    control_id: Mapped[str] = mapped_column(String(80), default="")  # "" for the oracle
    repeat_index: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|running|completed|failed|cancelled
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    outcome: Mapped[str | None] = mapped_column(String(24), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    oom_killed: Mapped[bool] = mapped_column(default=False)
    tests: Mapped[list] = mapped_column(JsonType, default=list)
    summary: Mapped[dict] = mapped_column(JsonType, default=dict)
    result_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    image: Mapped[str | None] = mapped_column(String(200), nullable=True)
    image_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    container_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    worker: Mapped[str | None] = mapped_column(String(120), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    sandbox: Mapped[dict] = mapped_column(JsonType, default=dict)  # effective isolation settings (from the daemon) + limits + measurements

    run: Mapped[EvaluationRun] = relationship(back_populates="results")


class PromptTemplate(_Mixin, Base):
    """Immutable, versioned prompt. A change is a new (name, version) row; runs snapshot the exact text they used."""

    __tablename__ = "prompt_templates"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_prompt_name_version"),)

    name: Mapped[str] = mapped_column(String(80), index=True)
    version: Mapped[int] = mapped_column(Integer)
    response_format: Mapped[str] = mapped_column(String(20))  # json_files | fenced_code
    system: Mapped[str] = mapped_column(Text)
    template: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text, default="")


class EvalConfig(_Mixin, Base):
    """Immutable, versioned evaluation configuration (models, parameters, trials, assertions, judge)."""

    __tablename__ = "eval_configs"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_evalconfig_name_version"),)

    name: Mapped[str] = mapped_column(String(80), index=True)
    version: Mapped[int] = mapped_column(Integer)
    config: Mapped[dict] = mapped_column(JsonType, default=dict)
    content_hash: Mapped[str] = mapped_column(String(64))


class EvalTrial(_Mixin, Base):
    """One model call for one task (plus its sandboxed execution and scoring). Everything shown in the trace explorer is stored here:
    only observable data (request, response, parse result, execution evidence, scoring decisions) - never hidden reasoning."""

    __tablename__ = "eval_trials"
    __table_args__ = (
        UniqueConstraint("run_id", "task_slug", "model_key", "trial_index", name="uq_trial_identity"),
        Index("ix_trial_run_status", "run_id", "status"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)
    task_slug: Mapped[str] = mapped_column(String(120))
    model_key: Mapped[str] = mapped_column(String(200))  # "<provider>/<model>#<config index>"
    provider: Mapped[str] = mapped_column(String(40), index=True)
    model: Mapped[str] = mapped_column(String(120))
    is_mock: Mapped[bool] = mapped_column(default=False)
    trial_index: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|calling|executing|completed|failed|cancelled
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    params: Mapped[dict] = mapped_column(JsonType, default=dict)
    request: Mapped[dict] = mapped_column(JsonType, default=dict)       # messages + parameters sent (no credentials)
    response_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    response_meta: Mapped[dict] = mapped_column(JsonType, default=dict)  # finish_reason, request id, retry events
    usage: Mapped[dict | None] = mapped_column(JsonType, nullable=True)  # null = provider reported none
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    parse: Mapped[dict] = mapped_column(JsonType, default=dict)
    extracted_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    exec_job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    score: Mapped[dict] = mapped_column(JsonType, default=dict)         # deterministic: assertions + rubric
    final_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    classification: Mapped[dict] = mapped_column(JsonType, default=dict)
    judge: Mapped[dict | None] = mapped_column(JsonType, nullable=True)  # subjective, advisory, never part of final_score
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    worker: Mapped[str | None] = mapped_column(String(120), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EvalBaseline(_Mixin, Base):
    """Immutable snapshot of a completed evaluation run. The snapshot holds the reduced trial data, so the baseline stays valid
    even if the source run is later changed or removed. Only `is_default` (a pointer) is mutable."""

    __tablename__ = "eval_baselines"
    __table_args__ = (UniqueConstraint("benchmark_id", "name", name="uq_baseline_name"),)

    name: Mapped[str] = mapped_column(String(120))
    benchmark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmarks.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("benchmark_versions.id", ondelete="SET NULL"), nullable=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="SET NULL"), nullable=True)
    is_default: Mapped[bool] = mapped_column(default=False)
    note: Mapped[str] = mapped_column(Text, default="")
    snapshot: Mapped[dict] = mapped_column(JsonType, default=dict)
    content_hash: Mapped[str] = mapped_column(String(64))


class QualityPolicy(_Mixin, Base):
    """Immutable, versioned quality-gate policy (identical content re-uses the existing version)."""

    __tablename__ = "quality_policies"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_policy_name_version"),)

    name: Mapped[str] = mapped_column(String(80), index=True)
    version: Mapped[int] = mapped_column(Integer)
    config: Mapped[dict] = mapped_column(JsonType, default=dict)
    content_hash: Mapped[str] = mapped_column(String(64))


class QualityCheck(_Mixin, Base):
    """A recorded quality-gate decision with its evidence."""

    __tablename__ = "quality_checks"

    benchmark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmarks.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("benchmark_versions.id", ondelete="SET NULL"), nullable=True)
    eval_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="SET NULL"), nullable=True)
    baseline_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("eval_baselines.id", ondelete="SET NULL"), nullable=True)
    policy_name: Mapped[str] = mapped_column(String(80), default="")
    policy_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decision: Mapped[str] = mapped_column(String(16), index=True)
    result: Mapped[dict] = mapped_column(JsonType, default=dict)


class RegressionReport(_Mixin, Base):
    """A stored baseline-vs-candidate comparison (used for regression-frequency analytics and downloadable reports)."""

    __tablename__ = "regression_reports"

    benchmark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmarks.id", ondelete="CASCADE"), index=True)
    candidate_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="SET NULL"), nullable=True)
    baseline_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("eval_baselines.id", ondelete="SET NULL"), nullable=True)
    base_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="SET NULL"), nullable=True)
    comparable: Mapped[bool] = mapped_column(default=True)
    regressions: Mapped[int] = mapped_column(Integer, default=0)
    improvements: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[dict] = mapped_column(JsonType, default=dict)


__all__ = [
    "Base", "Benchmark", "BenchmarkVersion", "Task", "Rubric", "EvaluationRun", "Finding", "ExecutionResult", "PromptTemplate", "EvalConfig", "EvalTrial",
    "EvalBaseline", "QualityPolicy", "QualityCheck", "RegressionReport",
    "RunStatus", "RunKind", "Severity", "SEVERITY_ORDER", "Confidence", "FindingCategory", "Verdict", "utcnow",
]
