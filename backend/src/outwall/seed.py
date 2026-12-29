"""Idempotent default seed loader for local startup."""

import json
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from outwall.config import get_settings
from outwall.models import (
    Company,
    ScoringWorkerState,
    Territory,
    User,
    UserSchedule,
)


def load_defaults_config(seed_path: Path | None = None) -> dict[str, Any]:
    """Load and parse the JSON defaults configuration."""
    path = seed_path or get_settings().seed_file
    with path.open("r", encoding="utf-8") as fh:
        data: dict[str, Any] = json.load(fh)
    return data


def seed_defaults(session: Session, seed_path: Path | None = None) -> None:
    """Seed the default local user, territories, and missing companies."""
    data = load_defaults_config(seed_path)
    user_cfg = data["default_user"]
    user_id = user_cfg["id"]

    user = session.get(User, user_id)
    if user is None:
        user = User(
            id=user_id,
            handle=user_cfg["handle"],
            display_name=user_cfg["display_name"],
        )
        session.add(user)
        session.flush()

    territory_count = session.scalar(
        select(func.count()).select_from(Territory).where(Territory.user_id == user_id)
    )
    if not territory_count:
        for item in data["territories"]:
            slug = item["slug"]
            session.add(
                Territory(
                    id=slug if user_id == "local-default" else f"{user_id}:{slug}",
                    user_id=user_id,
                    slug=slug,
                    label=item["label"],
                    country=item["country"],
                    currency=item["currency"],
                    min_base_salary=item["min_base_salary"],
                    priority=item.get("priority", 100),
                    patterns_json=item.get("patterns", []),
                    exclude_patterns_json=item.get("exclude_patterns", []),
                    ambiguous_city_json=item.get("ambiguous_city", {}),
                    state_abbrev=item.get("state_abbrev"),
                    remote_only=bool(item.get("remote_only", False)),
                )
            )

    existing_company_ids = set(session.scalars(select(Company.id)).all())
    for comp in data["companies"]:
        if comp["id"] in existing_company_ids:
            continue
        session.add(
            Company(
                id=comp["id"],
                name=comp["name"],
                connector_type=comp["connector_type"],
                connector_config_json=comp.get("connector_config_json", {}),
                broad_portal=comp.get("broad_portal", False),
                requires_leetcode=bool(comp.get("requires_leetcode", False)),
                enabled=comp.get("enabled", True),
            )
        )

    if session.get(ScoringWorkerState, user_id) is None:
        session.add(ScoringWorkerState(user_id=user_id))

    existing_schedule = session.scalar(
        select(UserSchedule).where(UserSchedule.user_id == user_id)
    )
    if existing_schedule is None:
        session.add(
            UserSchedule(
                user_id=user_id,
                enabled=False,
                cron_expression="0 8 * * *",
                timezone="America/Toronto",
                company_ids_json=None,
                max_batch=50,
                auto_score=True,
                notify_enabled=True,
                notify_min_flare="green",
            )
        )

    session.commit()
