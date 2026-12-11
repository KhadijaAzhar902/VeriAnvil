"""Phase 2: benchmark versions, QC run bookkeeping, structured findings

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column("benchmarks", sa.Column("slug", sa.String(100), nullable=True))
    op.create_unique_constraint("uq_benchmarks_slug", "benchmarks", ["slug"])

    op.create_table(
        "benchmark_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("benchmark_id", sa.Uuid(), sa.ForeignKey("benchmarks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.String(50), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("uncompressed_bytes", sa.BigInteger(), nullable=False),
        sa.Column("file_count", sa.Integer(), nullable=False),
        sa.Column("task_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("original_filename", sa.String(255), nullable=False, server_default=""),
        sa.Column("storage_key", sa.String(100), nullable=False),
        sa.Column("schema_version", sa.String(20), nullable=True),
        sa.Column("manifest", JSON, nullable=False),
        sa.Column("verdict", sa.String(10), nullable=True),
        sa.UniqueConstraint("benchmark_id", "version", name="uq_version_per_benchmark"),
        sa.UniqueConstraint("benchmark_id", "sha256", name="uq_sha_per_benchmark"),
    )
    op.create_index("ix_benchmark_versions_benchmark_id", "benchmark_versions", ["benchmark_id"])
    op.create_index("ix_benchmark_versions_sha256", "benchmark_versions", ["sha256"])

    op.add_column("tasks", sa.Column("version_id", sa.Uuid(), sa.ForeignKey("benchmark_versions.id", ondelete="CASCADE"), nullable=True))
    op.add_column("tasks", sa.Column("spec", JSON, nullable=False, server_default="{}"))
    op.create_index("ix_tasks_version_id", "tasks", ["version_id"])
    op.add_column("rubrics", sa.Column("source_path", sa.String(500), nullable=True))

    op.add_column("evaluation_runs", sa.Column("version_id", sa.Uuid(), sa.ForeignKey("benchmark_versions.id", ondelete="CASCADE"), nullable=True))
    op.add_column("evaluation_runs", sa.Column("verdict", sa.String(10), nullable=True))
    op.add_column("evaluation_runs", sa.Column("ruleset_version", sa.String(40), nullable=True))
    op.add_column("evaluation_runs", sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("evaluation_runs", sa.Column("error", sa.Text(), nullable=True))
    op.add_column("evaluation_runs", sa.Column("progress_total", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("evaluation_runs", sa.Column("progress_done", sa.Integer(), nullable=False, server_default="0"))
    op.create_index("ix_evaluation_runs_version_id", "evaluation_runs", ["version_id"])
    op.create_index(
        "uq_active_qc_run", "evaluation_runs", ["version_id", "ruleset_version"], unique=True,
        postgresql_where=sa.text("kind = 'qc' AND status IN ('queued','running','completed')"),
    )
    op.execute("UPDATE evaluation_runs SET status = 'completed' WHERE status = 'succeeded'")

    op.alter_column("findings", "code", new_column_name="rule_id", type_=sa.String(40))
    op.add_column("findings", sa.Column("task_slug", sa.String(120), nullable=True))
    op.add_column("findings", sa.Column("confidence", sa.String(12), nullable=False, server_default="confirmed"))
    op.add_column("findings", sa.Column("title", sa.String(200), nullable=False, server_default=""))
    op.add_column("findings", sa.Column("file_path", sa.String(500), nullable=True))
    op.add_column("findings", sa.Column("remediation", sa.Text(), nullable=False, server_default=""))
    op.add_column("findings", sa.Column("fingerprint", sa.String(64), nullable=False, server_default=""))
    op.execute("UPDATE findings SET fingerprint = id::text WHERE fingerprint = ''")
    op.create_index("ix_findings_rule_id", "findings", ["rule_id"])
    op.create_index("ix_findings_confidence", "findings", ["confidence"])
    op.create_unique_constraint("uq_finding_fingerprint_per_run", "findings", ["run_id", "fingerprint"])


def downgrade() -> None:
    raise NotImplementedError("Phase 2 migration is forward-only")
