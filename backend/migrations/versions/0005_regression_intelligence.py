"""Phase 5: baselines, quality policies/checks, regression reports

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _base():
    return [sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False)]


def upgrade() -> None:
    op.create_table(
        "eval_baselines", *_base(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("benchmark_id", sa.Uuid(), sa.ForeignKey("benchmarks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("benchmark_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("evaluation_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("snapshot", JSON, nullable=False), sa.Column("content_hash", sa.String(64), nullable=False),
        sa.UniqueConstraint("benchmark_id", "name", name="uq_baseline_name"))
    op.create_index("ix_eval_baselines_benchmark_id", "eval_baselines", ["benchmark_id"])
    op.create_table(
        "quality_policies", *_base(),
        sa.Column("name", sa.String(80), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("config", JSON, nullable=False), sa.Column("content_hash", sa.String(64), nullable=False),
        sa.UniqueConstraint("name", "version", name="uq_policy_name_version"))
    op.create_index("ix_quality_policies_name", "quality_policies", ["name"])
    op.create_table(
        "quality_checks", *_base(),
        sa.Column("benchmark_id", sa.Uuid(), sa.ForeignKey("benchmarks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("benchmark_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("eval_run_id", sa.Uuid(), sa.ForeignKey("evaluation_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("baseline_id", sa.Uuid(), sa.ForeignKey("eval_baselines.id", ondelete="SET NULL"), nullable=True),
        sa.Column("policy_name", sa.String(80), nullable=False, server_default=""), sa.Column("policy_version", sa.Integer(), nullable=True),
        sa.Column("decision", sa.String(16), nullable=False), sa.Column("result", JSON, nullable=False))
    op.create_index("ix_quality_checks_benchmark_id", "quality_checks", ["benchmark_id"])
    op.create_index("ix_quality_checks_decision", "quality_checks", ["decision"])
    op.create_table(
        "regression_reports", *_base(),
        sa.Column("benchmark_id", sa.Uuid(), sa.ForeignKey("benchmarks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("candidate_run_id", sa.Uuid(), sa.ForeignKey("evaluation_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("baseline_id", sa.Uuid(), sa.ForeignKey("eval_baselines.id", ondelete="SET NULL"), nullable=True),
        sa.Column("base_run_id", sa.Uuid(), sa.ForeignKey("evaluation_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("comparable", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("regressions", sa.Integer(), nullable=False, server_default="0"), sa.Column("improvements", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("result", JSON, nullable=False))
    op.create_index("ix_regression_reports_benchmark_id", "regression_reports", ["benchmark_id"])


def downgrade() -> None:
    raise NotImplementedError("forward-only")
