"""Add education_json and publications_json columns to dossiers table.

Revision ID: 0004_dossier_education_publications
Revises: 0003_tailor_sessions
Create Date: 2026-12-16 19:05:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_dossier_education_publications"
down_revision: str | Sequence[str] | None = "0003_tailor_sessions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    dossier_cols = {col["name"] for col in inspector.get_columns("dossiers")}

    with op.batch_alter_table("dossiers", schema=None) as batch_op:
        if "education_json" not in dossier_cols:
            batch_op.add_column(
                sa.Column(
                    "education_json",
                    sa.JSON(),
                    nullable=False,
                    server_default=sa.text("'[]'"),
                )
            )
        if "publications_json" not in dossier_cols:
            batch_op.add_column(
                sa.Column(
                    "publications_json",
                    sa.JSON(),
                    nullable=False,
                    server_default=sa.text("'[]'"),
                )
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    dossier_cols = {col["name"] for col in inspector.get_columns("dossiers")}

    with op.batch_alter_table("dossiers", schema=None) as batch_op:
        if "publications_json" in dossier_cols:
            batch_op.drop_column("publications_json")
        if "education_json" in dossier_cols:
            batch_op.drop_column("education_json")
