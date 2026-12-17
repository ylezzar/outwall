"""Add background scoring queue, worker leases/state, user schedules, and notification tracking.

Revision ID: 0005_scheduled_expeditions
Revises: 0004_dossier_education_publications
Create Date: 2026-12-16 20:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_scheduled_expeditions"
down_revision: str | Sequence[str] | None = "0004_dossier_education_publications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "worker_leases" not in existing_tables:
        op.create_table(
            "worker_leases",
            sa.Column("lease_name", sa.String(length=64), nullable=False),
            sa.Column("owner_id", sa.String(length=64), nullable=False),
            sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("lease_name"),
        )

    if "scoring_queue_items" not in existing_tables:
        op.create_table(
            "scoring_queue_items",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("user_id", sa.String(length=128), nullable=False),
            sa.Column("job_id", sa.String(length=36), nullable=False),
            sa.Column("expedition_id", sa.String(length=36), nullable=True),
            sa.Column("status", sa.String(length=24), nullable=False),
            sa.Column("priority_score", sa.Integer(), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False),
            sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("locked_by", sa.String(length=64), nullable=True),
            sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["expedition_id"], ["expeditions.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("user_id", "job_id", name="uq_scoring_queue_user_job"),
        )

    sq_indexes = {idx["name"] for idx in inspector.get_indexes("scoring_queue_items")}
    if op.f("ix_scoring_queue_items_user_id") not in sq_indexes:
        op.create_index(
            op.f("ix_scoring_queue_items_user_id"),
            "scoring_queue_items",
            ["user_id"],
            unique=False,
        )
    if op.f("ix_scoring_queue_items_job_id") not in sq_indexes:
        op.create_index(
            op.f("ix_scoring_queue_items_job_id"),
            "scoring_queue_items",
            ["job_id"],
            unique=False,
        )
    if op.f("ix_scoring_queue_items_expedition_id") not in sq_indexes:
        op.create_index(
            op.f("ix_scoring_queue_items_expedition_id"),
            "scoring_queue_items",
            ["expedition_id"],
            unique=False,
        )
    if "ix_scoring_queue_claim" not in sq_indexes:
        op.create_index(
            "ix_scoring_queue_claim",
            "scoring_queue_items",
            ["status", "next_attempt_at", "priority_score"],
            unique=False,
        )

    if "scoring_worker_state" not in existing_tables:
        op.create_table(
            "scoring_worker_state",
            sa.Column("user_id", sa.String(length=128), nullable=False),
            sa.Column("paused", sa.Boolean(), nullable=False),
            sa.Column("status", sa.String(length=24), nullable=False),
            sa.Column("active_provider", sa.String(length=32), nullable=True),
            sa.Column("active_model", sa.String(length=128), nullable=True),
            sa.Column("fallback_index", sa.Integer(), nullable=False),
            sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("consecutive_failures", sa.Integer(), nullable=False),
            sa.Column("completed_in_run", sa.Integer(), nullable=False),
            sa.Column("failed_in_run", sa.Integer(), nullable=False),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("user_id"),
        )

    if "user_schedules" not in existing_tables:
        op.create_table(
            "user_schedules",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("user_id", sa.String(length=128), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False),
            sa.Column("cron_expression", sa.String(length=64), nullable=False),
            sa.Column("timezone", sa.String(length=64), nullable=False),
            sa.Column("company_ids_json", sa.JSON(), nullable=True),
            sa.Column("max_batch", sa.Integer(), nullable=False),
            sa.Column("auto_score", sa.Boolean(), nullable=False),
            sa.Column("notify_enabled", sa.Boolean(), nullable=False),
            sa.Column("notify_min_flare", sa.String(length=16), nullable=False),
            sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_expedition_id", sa.String(length=36), nullable=True),
            sa.Column("last_status", sa.String(length=32), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("running_lock_owner", sa.String(length=64), nullable=True),
            sa.Column("running_lock_acquired_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["last_expedition_id"], ["expeditions.id"], ondelete="SET NULL"
            ),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("user_id", name="uq_user_schedules_user_id"),
        )

    sched_indexes = {idx["name"] for idx in inspector.get_indexes("user_schedules")}
    if op.f("ix_user_schedules_user_id") not in sched_indexes:
        op.create_index(
            op.f("ix_user_schedules_user_id"),
            "user_schedules",
            ["user_id"],
            unique=False,
        )

    exp_cols = {col["name"] for col in inspector.get_columns("expeditions")}
    if "trigger_source" not in exp_cols:
        with op.batch_alter_table("expeditions", schema=None) as batch_op:
            batch_op.add_column(
                sa.Column(
                    "trigger_source",
                    sa.String(length=32),
                    nullable=False,
                    server_default=sa.text("'manual'"),
                )
            )

    ujs_cols = {col["name"] for col in inspector.get_columns("user_job_states")}
    ujs_indexes = {idx["name"] for idx in inspector.get_indexes("user_job_states")}
    if "notified_at" not in ujs_cols:
        with op.batch_alter_table("user_job_states", schema=None) as batch_op:
            batch_op.add_column(
                sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True)
            )
            batch_op.create_index(
                op.f("ix_user_job_states_notified_at"),
                ["notified_at"],
                unique=False,
            )
    elif op.f("ix_user_job_states_notified_at") not in ujs_indexes:
        op.create_index(
            op.f("ix_user_job_states_notified_at"),
            "user_job_states",
            ["notified_at"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "user_job_states" in existing_tables:
        ujs_cols = {col["name"] for col in inspector.get_columns("user_job_states")}
        ujs_indexes = {idx["name"] for idx in inspector.get_indexes("user_job_states")}
        with op.batch_alter_table("user_job_states", schema=None) as batch_op:
            if op.f("ix_user_job_states_notified_at") in ujs_indexes:
                batch_op.drop_index(op.f("ix_user_job_states_notified_at"))
            if "notified_at" in ujs_cols:
                batch_op.drop_column("notified_at")

    if "expeditions" in existing_tables:
        exp_cols = {col["name"] for col in inspector.get_columns("expeditions")}
        if "trigger_source" in exp_cols:
            with op.batch_alter_table("expeditions", schema=None) as batch_op:
                batch_op.drop_column("trigger_source")

    if "user_schedules" in existing_tables:
        sched_indexes = {idx["name"] for idx in inspector.get_indexes("user_schedules")}
        if op.f("ix_user_schedules_user_id") in sched_indexes:
            op.drop_index(op.f("ix_user_schedules_user_id"), table_name="user_schedules")
        op.drop_table("user_schedules")

    if "scoring_worker_state" in existing_tables:
        op.drop_table("scoring_worker_state")

    if "scoring_queue_items" in existing_tables:
        sq_indexes = {idx["name"] for idx in inspector.get_indexes("scoring_queue_items")}
        if "ix_scoring_queue_claim" in sq_indexes:
            op.drop_index("ix_scoring_queue_claim", table_name="scoring_queue_items")
        if op.f("ix_scoring_queue_items_expedition_id") in sq_indexes:
            op.drop_index(
                op.f("ix_scoring_queue_items_expedition_id"),
                table_name="scoring_queue_items",
            )
        if op.f("ix_scoring_queue_items_job_id") in sq_indexes:
            op.drop_index(
                op.f("ix_scoring_queue_items_job_id"),
                table_name="scoring_queue_items",
            )
        if op.f("ix_scoring_queue_items_user_id") in sq_indexes:
            op.drop_index(
                op.f("ix_scoring_queue_items_user_id"),
                table_name="scoring_queue_items",
            )
        op.drop_table("scoring_queue_items")

    if "worker_leases" in existing_tables:
        op.drop_table("worker_leases")
