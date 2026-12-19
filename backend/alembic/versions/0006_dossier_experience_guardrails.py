"""Add years_of_experience and YoE overage columns to dossiers table.

Revision ID: 0006_dossier_experience_guardrails
Revises: 0005_scheduled_expeditions
Create Date: 2026-12-18 20:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006_dossier_experience_guardrails"
down_revision: str | Sequence[str] | None = "0005_scheduled_expeditions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    dossier_cols = {col["name"] for col in inspector.get_columns("dossiers")}

    with op.batch_alter_table("dossiers", schema=None) as batch_op:
        if "years_of_experience" not in dossier_cols:
            batch_op.add_column(
                sa.Column("years_of_experience", sa.Float(), nullable=True)
            )
        if "yoe_green_max_overage" not in dossier_cols:
            batch_op.add_column(
                sa.Column(
                    "yoe_green_max_overage",
                    sa.Integer(),
                    nullable=False,
                    server_default=sa.text("2"),
                )
            )
        if "yoe_amber_max_overage" not in dossier_cols:
            batch_op.add_column(
                sa.Column(
                    "yoe_amber_max_overage",
                    sa.Integer(),
                    nullable=False,
                    server_default=sa.text("4"),
                )
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    dossier_cols = {col["name"] for col in inspector.get_columns("dossiers")}

    with op.batch_alter_table("dossiers", schema=None) as batch_op:
        if "yoe_amber_max_overage" in dossier_cols:
            batch_op.drop_column("yoe_amber_max_overage")
        if "yoe_green_max_overage" in dossier_cols:
            batch_op.drop_column("yoe_green_max_overage")
        if "years_of_experience" in dossier_cols:
            batch_op.drop_column("years_of_experience")
