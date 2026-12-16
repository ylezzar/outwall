"""Initial Outwall database schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-15 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "companies",
        sa.Column("id", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("connector_type", sa.String(length=64), nullable=False),
        sa.Column("connector_config_json", sa.JSON(), nullable=False),
        sa.Column("broad_portal", sa.Boolean(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "users",
        sa.Column("id", sa.String(length=128), nullable=False),
        sa.Column("handle", sa.String(length=128), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("handle"),
    )

    op.create_table(
        "expeditions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("triggered_by_user_id", sa.String(length=128), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("company_ids_json", sa.JSON(), nullable=False),
        sa.Column("stats_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["triggered_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_expeditions_triggered_by_user_id"),
        "expeditions",
        ["triggered_by_user_id"],
        unique=False,
    )

    op.create_table(
        "jobs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("company_id", sa.String(length=128), nullable=False),
        sa.Column("external_id", sa.String(length=255), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("location_raw", sa.Text(), nullable=False),
        sa.Column("locations_json", sa.JSON(), nullable=False),
        sa.Column("team", sa.String(length=255), nullable=True),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("posted_date", sa.String(length=64), nullable=True),
        sa.Column("description_text", sa.Text(), nullable=True),
        sa.Column("salary_min", sa.Integer(), nullable=True),
        sa.Column("salary_max", sa.Integer(), nullable=True),
        sa.Column("salary_currency", sa.String(length=8), nullable=True),
        sa.Column("salary_raw", sa.String(length=255), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "external_id", name="uq_jobs_company_external_id"),
    )
    op.create_index(op.f("ix_jobs_company_id"), "jobs", ["company_id"], unique=False)

    op.create_table(
        "territories",
        sa.Column("id", sa.String(length=128), nullable=False),
        sa.Column("user_id", sa.String(length=128), nullable=False),
        sa.Column("slug", sa.String(length=128), nullable=False),
        sa.Column("label", sa.String(length=255), nullable=False),
        sa.Column("country", sa.String(length=16), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("min_base_salary", sa.Integer(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("patterns_json", sa.JSON(), nullable=False),
        sa.Column("exclude_patterns_json", sa.JSON(), nullable=False),
        sa.Column("ambiguous_city_json", sa.JSON(), nullable=False),
        sa.Column("state_abbrev", sa.String(length=16), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "slug", name="uq_territories_user_slug"),
    )
    op.create_index(op.f("ix_territories_user_id"), "territories", ["user_id"], unique=False)

    op.create_table(
        "user_job_states",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=128), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("matched_territory_id", sa.String(length=128), nullable=True),
        sa.Column("matched_territories_json", sa.JSON(), nullable=False),
        sa.Column("pre_score", sa.Integer(), nullable=False),
        sa.Column("matched_keywords_json", sa.JSON(), nullable=False),
        sa.Column("salary_status", sa.String(length=32), nullable=False),
        sa.Column("triage_status", sa.String(length=32), nullable=False),
        sa.Column("filter_reason", sa.String(length=255), nullable=True),
        sa.Column("flare", sa.String(length=16), nullable=True),
        sa.Column("ai_score", sa.Integer(), nullable=True),
        sa.Column("best_archetype", sa.String(length=255), nullable=True),
        sa.Column("dealbreakers_json", sa.JSON(), nullable=False),
        sa.Column("why_fit", sa.Text(), nullable=True),
        sa.Column("main_gap", sa.Text(), nullable=True),
        sa.Column("resume_angle", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["matched_territory_id"], ["territories.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "job_id", name="uq_user_job_states_user_job"),
    )
    op.create_index(
        op.f("ix_user_job_states_job_id"), "user_job_states", ["job_id"], unique=False
    )
    op.create_index(
        op.f("ix_user_job_states_matched_territory_id"),
        "user_job_states",
        ["matched_territory_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_job_states_user_id"), "user_job_states", ["user_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_user_job_states_user_id"), table_name="user_job_states")
    op.drop_index(
        op.f("ix_user_job_states_matched_territory_id"), table_name="user_job_states"
    )
    op.drop_index(op.f("ix_user_job_states_job_id"), table_name="user_job_states")
    op.drop_table("user_job_states")

    op.drop_index(op.f("ix_territories_user_id"), table_name="territories")
    op.drop_table("territories")

    op.drop_index(op.f("ix_jobs_company_id"), table_name="jobs")
    op.drop_table("jobs")

    op.drop_index(op.f("ix_expeditions_triggered_by_user_id"), table_name="expeditions")
    op.drop_table("expeditions")

    op.drop_table("users")
    op.drop_table("companies")
