"""Add user-scoped tailor_sessions table and applied_tailor_session_id link.

Revision ID: 0003_tailor_sessions
Revises: 0002_dossier_and_flare_scoring
Create Date: 2026-12-16 15:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003_tailor_sessions"
down_revision: str | Sequence[str] | None = "0002_dossier_and_flare_scoring"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "tailor_sessions" not in existing_tables:
        op.create_table(
            "tailor_sessions",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("user_id", sa.String(length=128), nullable=False),
            sa.Column("job_id", sa.String(length=36), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("model", sa.String(length=128), nullable=False),
            sa.Column("gap_questions_json", sa.JSON(), nullable=False),
            sa.Column("gap_answers_json", sa.JSON(), nullable=False),
            sa.Column("tailored_content_json", sa.JSON(), nullable=True),
            sa.Column("interview_prep_json", sa.JSON(), nullable=True),
            sa.Column("pdf_path", sa.Text(), nullable=True),
            sa.Column("typst_path", sa.Text(), nullable=True),
            sa.Column("pdf_filename", sa.String(length=255), nullable=True),
            sa.Column("page_count", sa.Integer(), nullable=True),
            sa.Column("compile_attempts", sa.Integer(), nullable=False),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )

    existing_tailor_indexes = {
        idx["name"] for idx in inspector.get_indexes("tailor_sessions")
    }
    if op.f("ix_tailor_sessions_user_id") not in existing_tailor_indexes:
        op.create_index(
            op.f("ix_tailor_sessions_user_id"),
            "tailor_sessions",
            ["user_id"],
            unique=False,
        )
    if op.f("ix_tailor_sessions_job_id") not in existing_tailor_indexes:
        op.create_index(
            op.f("ix_tailor_sessions_job_id"),
            "tailor_sessions",
            ["job_id"],
            unique=False,
        )

    ujs_cols = {col["name"] for col in inspector.get_columns("user_job_states")}
    if "applied_tailor_session_id" not in ujs_cols:
        with op.batch_alter_table("user_job_states", schema=None) as batch_op:
            batch_op.add_column(
                sa.Column("applied_tailor_session_id", sa.String(length=36), nullable=True)
            )
            batch_op.create_foreign_key(
                "fk_user_job_states_applied_tailor_session_id",
                "tailor_sessions",
                ["applied_tailor_session_id"],
                ["id"],
                ondelete="SET NULL",
            )
            batch_op.create_index(
                op.f("ix_user_job_states_applied_tailor_session_id"),
                ["applied_tailor_session_id"],
                unique=False,
            )


def downgrade() -> None:
    with op.batch_alter_table("user_job_states", schema=None) as batch_op:
        batch_op.drop_index(op.f("ix_user_job_states_applied_tailor_session_id"))
        batch_op.drop_constraint(
            "fk_user_job_states_applied_tailor_session_id", type_="foreignkey"
        )
        batch_op.drop_column("applied_tailor_session_id")

    op.drop_index(op.f("ix_tailor_sessions_job_id"), table_name="tailor_sessions")
    op.drop_index(op.f("ix_tailor_sessions_user_id"), table_name="tailor_sessions")
    op.drop_table("tailor_sessions")
