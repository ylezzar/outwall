"""Add jobs.posted_at normalized posted timestamp and backfill existing rows.

Revision ID: 0009_jobs_posted_at
Revises: 0008_dossier_original_yaml_fields
Create Date: 2026-12-21 12:00:00.000000
"""

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op
from outwall.connectors.dates import parse_posted_at

revision: str = "0009_jobs_posted_at"
down_revision: str | Sequence[str] | None = "0008_dossier_original_yaml_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BATCH_SIZE = 500


def _as_utc(value: object) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _backfill_posted_at(bind: sa.Connection) -> None:
    jobs = sa.table(
        "jobs",
        sa.column("id", sa.String),
        sa.column("posted_date", sa.String),
        sa.column("posted_at", sa.DateTime(timezone=True)),
        sa.column("last_seen_at", sa.DateTime(timezone=True)),
    )
    last_id = ""
    while True:
        rows = bind.execute(
            sa.select(jobs.c.id, jobs.c.posted_date, jobs.c.last_seen_at)
            .where(jobs.c.id > last_id)
            .order_by(jobs.c.id)
            .limit(_BATCH_SIZE)
        ).all()
        if not rows:
            break
        for job_id, posted_date, last_seen_at in rows:
            if not posted_date:
                continue
            parsed = parse_posted_at(posted_date, now=_as_utc(last_seen_at))
            if parsed is not None:
                bind.execute(
                    jobs.update()
                    .where(jobs.c.id == job_id)
                    .values(posted_at=parsed)
                )
        last_id = rows[-1][0]


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    job_cols = {col["name"] for col in inspector.get_columns("jobs")}

    if "posted_at" not in job_cols:
        with op.batch_alter_table("jobs", schema=None) as batch_op:
            batch_op.add_column(
                sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True)
            )
        _backfill_posted_at(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    job_cols = {col["name"] for col in inspector.get_columns("jobs")}

    if "posted_at" in job_cols:
        with op.batch_alter_table("jobs", schema=None) as batch_op:
            batch_op.drop_column("posted_at")
