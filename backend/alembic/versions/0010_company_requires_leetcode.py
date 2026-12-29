"""Add companies.requires_leetcode boolean column and backfill known employers.

Revision ID: 0010_company_requires_leetcode
Revises: 0009_jobs_posted_at
Create Date: 2026-12-28 21:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010_company_requires_leetcode"
down_revision: str | Sequence[str] | None = "0009_jobs_posted_at"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LEETCODE_COMPANY_IDS: tuple[str, ...] = (
    "amazon",
    "apple",
    "arista",
    "broadcom",
    "cisco",
    "crowdstrike",
    "databricks",
    "datadog",
    "fortinet",
    "google",
    "meta",
    "microsoft",
    "netskope",
    "nvidia",
    "oracle",
    "paloaltonetworks",
    "purestorage",
    "qualcomm",
    "samsung",
    "snap",
    "uber",
    "zscaler",
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    company_cols = {col["name"] for col in inspector.get_columns("companies")}

    if "requires_leetcode" not in company_cols:
        op.add_column(
            "companies",
            sa.Column(
                "requires_leetcode",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )
        companies = sa.table(
            "companies",
            sa.column("id", sa.String),
            sa.column("requires_leetcode", sa.Boolean),
        )
        bind.execute(
            companies.update()
            .where(companies.c.id.in_(_LEETCODE_COMPANY_IDS))
            .values(requires_leetcode=True)
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    company_cols = {col["name"] for col in inspector.get_columns("companies")}

    if "requires_leetcode" in company_cols:
        op.drop_column("companies", "requires_leetcode")
