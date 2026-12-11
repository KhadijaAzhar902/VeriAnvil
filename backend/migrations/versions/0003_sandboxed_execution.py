"""Phase 3: sandbox jobs on execution_results, runtime verdicts, runtime run bookkeeping

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column("benchmarks", sa.Column("runtime_verdict", sa.String(16), nullable=True))
    op.add_column("benchmark_versions", sa.Column("runtime_verdict", sa.String(16), nullable=True))

    op.alter_column("evaluation_runs", "verdict", type_=sa.String(16))  # room for INCONCLUSIVE
    op.add_column("evaluation_runs", sa.Column("config", JSON, nullable=False, server_default="{}"))
    op.create_index(
        "uq_active_runtime_run", "evaluation_runs", ["version_id"], unique=True,
        postgresql_where=sa.text("kind = 'oracle' AND status IN ('queued','running')"),
    )

    for name, col in [
        ("task_slug", sa.Column("task_slug", sa.String(120), nullable=False, server_default="")),
        ("control_id", sa.Column("control_id", sa.String(80), nullable=False, server_default="")),
        ("repeat_index", sa.Column("repeat_index", sa.Integer(), nullable=False, server_default="0")),
        ("status", sa.Column("status", sa.String(20), nullable=False, server_default="queued")),
        ("attempts", sa.Column("attempts", sa.Integer(), nullable=False, server_default="0")),
        ("outcome", sa.Column("outcome", sa.String(24), nullable=True)),
        ("started_at", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True)),
        ("finished_at", sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True)),
        ("oom_killed", sa.Column("oom_killed", sa.Boolean(), nullable=False, server_default=sa.false())),
        ("tests", sa.Column("tests", JSON, nullable=False, server_default="[]")),
        ("summary", sa.Column("summary", JSON, nullable=False, server_default="{}")),
        ("result_digest", sa.Column("result_digest", sa.String(64), nullable=True)),
        ("image", sa.Column("image", sa.String(200), nullable=True)),
        ("image_id", sa.Column("image_id", sa.String(100), nullable=True)),
        ("container_id", sa.Column("container_id", sa.String(80), nullable=True)),
        ("worker", sa.Column("worker", sa.String(120), nullable=True)),
        ("error", sa.Column("error", sa.Text(), nullable=True)),
        ("sandbox", sa.Column("sandbox", JSON, nullable=False, server_default="{}")),
    ]:
        op.add_column("execution_results", col)
    op.create_index("ix_execution_results_status", "execution_results", ["status"])
    op.create_unique_constraint("uq_job_identity", "execution_results", ["run_id", "task_id", "phase", "control_id", "repeat_index"])


def downgrade() -> None:
    raise NotImplementedError("Phase 3 migration is forward-only")
