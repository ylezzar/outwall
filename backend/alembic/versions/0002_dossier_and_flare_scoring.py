"""Add user-scoped dossiers table and Stage-3 Flare scoring columns.

Revision ID: 0002_dossier_and_flare_scoring
Revises: 0001_initial_schema
Create Date: 2026-12-15 21:05:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002_dossier_and_flare_scoring"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "dossiers",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=128), nullable=False),
        sa.Column("headline", sa.String(length=255), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("work_authorization_json", sa.JSON(), nullable=False),
        sa.Column("role_archetypes_json", sa.JSON(), nullable=False),
        sa.Column("skills_json", sa.JSON(), nullable=False),
        sa.Column("verified_skills_json", sa.JSON(), nullable=False),
        sa.Column("experience_highlights_json", sa.JSON(), nullable=False),
        sa.Column("verified_facts_json", sa.JSON(), nullable=False),
        sa.Column("non_experience_guardrails_json", sa.JSON(), nullable=False),
        sa.Column("source_format", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_dossiers_user_id"),
    )
    op.create_index(op.f("ix_dossiers_user_id"), "dossiers", ["user_id"], unique=False)

    with op.batch_alter_table("user_job_states", schema=None) as batch_op:
        batch_op.add_column(sa.Column("landing_odds", sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column("notes", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("scoring_provider", sa.String(length=32), nullable=True)
        )
        batch_op.add_column(sa.Column("scoring_model", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("scored_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(
            sa.Column("status_updated_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("last_expedition_id", sa.String(length=36), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_user_job_states_last_expedition_id",
            "expeditions",
            ["last_expedition_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            op.f("ix_user_job_states_last_expedition_id"),
            ["last_expedition_id"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("user_job_states", schema=None) as batch_op:
        batch_op.drop_index(op.f("ix_user_job_states_last_expedition_id"))
        batch_op.drop_constraint(
            "fk_user_job_states_last_expedition_id", type_="foreignkey"
        )
        batch_op.drop_column("last_expedition_id")
        batch_op.drop_column("status_updated_at")
        batch_op.drop_column("scored_at")
        batch_op.drop_column("scoring_model")
        batch_op.drop_column("scoring_provider")
        batch_op.drop_column("notes")
        batch_op.drop_column("landing_odds")

    op.drop_index(op.f("ix_dossiers_user_id"), table_name="dossiers")
    op.drop_table("dossiers")
