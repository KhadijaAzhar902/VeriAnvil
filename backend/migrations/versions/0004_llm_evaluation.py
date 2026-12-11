"""Phase 4: prompt templates, eval configs, eval trials

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "prompt_templates",
        sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("name", sa.String(80), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("response_format", sa.String(20), nullable=False), sa.Column("system", sa.Text(), nullable=False),
        sa.Column("template", sa.Text(), nullable=False), sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.UniqueConstraint("name", "version", name="uq_prompt_name_version"))
    op.create_index("ix_prompt_templates_name", "prompt_templates", ["name"])
    op.create_table(
        "eval_configs",
        sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("name", sa.String(80), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("config", JSON, nullable=False), sa.Column("content_hash", sa.String(64), nullable=False),
        sa.UniqueConstraint("name", "version", name="uq_evalconfig_name_version"))
    op.create_index("ix_eval_configs_name", "eval_configs", ["name"])
    op.create_table(
        "eval_trials",
        sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("task_slug", sa.String(120), nullable=False), sa.Column("model_key", sa.String(200), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False), sa.Column("model", sa.String(120), nullable=False),
        sa.Column("is_mock", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("trial_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("params", JSON, nullable=False), sa.Column("request", JSON, nullable=False),
        sa.Column("response_text", sa.Text(), nullable=True), sa.Column("response_meta", JSON, nullable=False),
        sa.Column("usage", JSON, nullable=True), sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Float(), nullable=True), sa.Column("parse", JSON, nullable=False),
        sa.Column("extracted_code", sa.Text(), nullable=True), sa.Column("exec_job_id", sa.Uuid(), nullable=True),
        sa.Column("score", JSON, nullable=False), sa.Column("final_score", sa.Float(), nullable=True),
        sa.Column("classification", JSON, nullable=False), sa.Column("judge", JSON, nullable=True),
        sa.Column("error", sa.Text(), nullable=True), sa.Column("worker", sa.String(120), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True), sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("run_id", "task_slug", "model_key", "trial_index", name="uq_trial_identity"))
    for c in ("run_id", "provider", "status"):
        op.create_index(f"ix_eval_trials_{c}", "eval_trials", [c])
    op.create_index("ix_trial_run_status", "eval_trials", ["run_id", "status"])


def downgrade() -> None:
    raise NotImplementedError("forward-only")
