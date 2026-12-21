"""Add optional academic experience and publication records columns to dossiers.

Revision ID: 0008_dossier_original_yaml_fields
Revises: 0007_remote_territories
Create Date: 2026-12-20 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008_dossier_original_yaml_fields"
down_revision: str | Sequence[str] | None = "0007_remote_territories"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    dossier_cols = {col["name"] for col in inspector.get_columns("dossiers")}

    with op.batch_alter_table("dossiers", schema=None) as batch_op:
        if "optional_academic_experience_json" not in dossier_cols:
            batch_op.add_column(
                sa.Column(
                    "optional_academic_experience_json",
                    sa.JSON(),
                    nullable=False,
                    server_default=sa.text("'{}'"),
                )
            )
        if "publication_records_json" not in dossier_cols:
            batch_op.add_column(
                sa.Column(
                    "publication_records_json",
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
        if "publication_records_json" in dossier_cols:
            batch_op.drop_column("publication_records_json")
        if "optional_academic_experience_json" in dossier_cols:
            batch_op.drop_column("optional_academic_experience_json")
