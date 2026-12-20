"""Add jobs.workplace_type and territories.remote_only columns.

Revision ID: 0007_remote_territories
Revises: 0006_dossier_experience_guardrails
Create Date: 2026-12-19 21:40:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007_remote_territories"
down_revision: str | Sequence[str] | None = "0006_dossier_experience_guardrails"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    job_cols = {col["name"] for col in inspector.get_columns("jobs")}
    territory_cols = {col["name"] for col in inspector.get_columns("territories")}

    if "workplace_type" not in job_cols:
        with op.batch_alter_table("jobs", schema=None) as batch_op:
            batch_op.add_column(
                sa.Column("workplace_type", sa.String(length=16), nullable=True)
            )

    if "remote_only" not in territory_cols:
        with op.batch_alter_table("territories", schema=None) as batch_op:
            batch_op.add_column(
                sa.Column(
                    "remote_only",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    job_cols = {col["name"] for col in inspector.get_columns("jobs")}
    territory_cols = {col["name"] for col in inspector.get_columns("territories")}

    if "remote_only" in territory_cols:
        with op.batch_alter_table("territories", schema=None) as batch_op:
            batch_op.drop_column("remote_only")

    if "workplace_type" in job_cols:
        with op.batch_alter_table("jobs", schema=None) as batch_op:
            batch_op.drop_column("workplace_type")
