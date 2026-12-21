"""Normalize raw ATS job posting dates into UTC timestamps."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

_RELATIVE_POSTED_RE = re.compile(
    r"^posted\s+(today|yesterday|(\d+)\+?\s+days?\s+ago)$",
    re.IGNORECASE,
)


def parse_posted_at(raw: str | None, *, now: datetime | None = None) -> datetime | None:
    """Parse an ATS posted-date string into an aware UTC datetime.

    Supports ISO dates/timestamps, ``"December 11, 2026"``, epoch seconds or
    milliseconds, and Workday relative phrases (``Posted Today``,
    ``Posted Yesterday``, ``Posted N Days Ago``, ``Posted N+ Days Ago``).
    Relative phrases resolve against the UTC calendar date of ``now`` at
    00:00:00Z. Unknown, blank, or invalid input returns ``None`` and never
    raises.
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None

    if text.isdigit():
        try:
            epoch = int(text)
        except ValueError:
            return None
        if epoch >= 10**11:
            epoch = epoch / 1000
        try:
            return datetime.fromtimestamp(epoch, tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None

    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        parsed = None
    if parsed is not None:
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)

    try:
        return datetime.strptime(text, "%B %d, %Y").replace(tzinfo=UTC)
    except ValueError:
        pass

    relative = _RELATIVE_POSTED_RE.match(text)
    if relative is not None:
        anchor = now if now is not None else datetime.now(UTC)
        if anchor.tzinfo is None:
            anchor = anchor.replace(tzinfo=UTC)
        base = anchor.astimezone(UTC).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        token = relative.group(1).lower()
        if token == "today":
            days = 0
        elif token == "yesterday":
            days = 1
        else:
            days = int(relative.group(2))
        return base - timedelta(days=days)

    return None
