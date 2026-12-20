"""User territory management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from outwall.api.deps import get_current_user_id, get_db
from outwall.models import Territory
from outwall.schemas import TerritoryBulkUpdateRequest, TerritoryResponse

router = APIRouter(prefix="/api/v1/territories", tags=["territories"])


@router.get("", response_model=list[TerritoryResponse])
def list_territories(
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> list[Territory]:
    """List the active user's configured target territories ordered by priority."""
    return list(
        db.scalars(
            select(Territory)
            .where(Territory.user_id == user_id)
            .order_by(Territory.priority, Territory.slug)
        ).all()
    )


@router.put("", response_model=list[TerritoryResponse])
def replace_territories(
    payload: TerritoryBulkUpdateRequest,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> list[Territory]:
    """Upsert user territories by slug and remove omitted slugs."""
    existing_rows = list(
        db.scalars(select(Territory).where(Territory.user_id == user_id)).all()
    )
    by_slug = {row.slug: row for row in existing_rows}
    incoming_slugs = {item.slug for item in payload.territories}

    for slug, existing in by_slug.items():
        if slug not in incoming_slugs:
            db.delete(existing)
    db.flush()

    for item in payload.territories:
        existing = by_slug.get(item.slug)
        if existing is not None:
            existing.label = item.label
            existing.country = item.country
            existing.currency = item.currency
            existing.min_base_salary = item.min_base_salary
            existing.priority = item.priority
            existing.patterns_json = item.patterns_json
            existing.exclude_patterns_json = item.exclude_patterns_json
            existing.ambiguous_city_json = item.ambiguous_city_json
            existing.state_abbrev = item.state_abbrev
            existing.remote_only = item.remote_only
        else:
            territory_id = item.slug if user_id == "local-default" else f"{user_id}:{item.slug}"
            db.add(
                Territory(
                    id=territory_id,
                    user_id=user_id,
                    slug=item.slug,
                    label=item.label,
                    country=item.country,
                    currency=item.currency,
                    min_base_salary=item.min_base_salary,
                    priority=item.priority,
                    patterns_json=item.patterns_json,
                    exclude_patterns_json=item.exclude_patterns_json,
                    ambiguous_city_json=item.ambiguous_city_json,
                    state_abbrev=item.state_abbrev,
                    remote_only=item.remote_only,
                )
            )

    db.commit()
    return list(
        db.scalars(
            select(Territory)
            .where(Territory.user_id == user_id)
            .order_by(Territory.priority, Territory.slug)
        ).all()
    )
