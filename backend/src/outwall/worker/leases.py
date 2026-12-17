"""Single-flight database lease helpers for worker and scheduler coordination."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, or_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from outwall.models import WorkerLease


def acquire_or_renew_lease(
    session: Session,
    *,
    lease_name: str,
    owner_id: str,
    ttl_seconds: int,
    now: datetime | None = None,
) -> bool:
    """Atomically acquire an expired/absent lease or renew an existing owned lease."""
    ref = now or datetime.now(UTC)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=UTC)
    expires_at = ref + timedelta(seconds=max(5, ttl_seconds))

    existing = session.get(WorkerLease, lease_name)
    if existing is None:
        session.add(
            WorkerLease(
                lease_name=lease_name,
                owner_id=owner_id,
                acquired_at=ref,
                heartbeat_at=ref,
                expires_at=expires_at,
            )
        )
        try:
            session.commit()
            return True
        except IntegrityError:
            session.rollback()

    stmt = (
        update(WorkerLease)
        .where(
            WorkerLease.lease_name == lease_name,
            or_(
                WorkerLease.owner_id == owner_id,
                WorkerLease.expires_at <= ref,
            ),
        )
        .values(
            owner_id=owner_id,
            heartbeat_at=ref,
            expires_at=expires_at,
        )
        .execution_options(synchronize_session=False)
    )
    res = session.execute(stmt)
    session.commit()
    session.expire_all()
    return int(res.rowcount or 0) > 0


def release_lease(
    session: Session,
    *,
    lease_name: str,
    owner_id: str,
) -> None:
    """Release a lease if still held by owner_id."""
    session.execute(
        delete(WorkerLease).where(
            WorkerLease.lease_name == lease_name,
            WorkerLease.owner_id == owner_id,
        )
    )
    session.commit()
