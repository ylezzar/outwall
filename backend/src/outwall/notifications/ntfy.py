"""ntfy.sh / self-hosted ntfy notification adapter."""

from __future__ import annotations

import httpx

from outwall.notifications.base import (
    DigestJobEntry,
    NotificationAdapter,
    build_digest_text,
)
from outwall.schemas import NotificationChannelResult


class NtfyAdapter(NotificationAdapter):
    """Deliver concise Markdown digest alerts via ntfy HTTP POST."""

    channel_name = "ntfy"

    def __init__(
        self,
        *,
        url: str | None,
        token: str | None = None,
        priority: str = "default",
        timeout_seconds: float = 15.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._url = url.strip() if url and url.strip() else None
        self._token = token.strip() if token and token.strip() else None
        self._priority = priority.strip() or "default"
        self._timeout_seconds = timeout_seconds
        self._http_client = http_client

    def is_configured(self) -> bool:
        return self._url is not None

    def send(
        self,
        entries: list[DigestJobEntry],
        *,
        public_url: str,
        is_test: bool = False,
    ) -> NotificationChannelResult:
        if not self._url:
            return NotificationChannelResult(
                channel="ntfy",
                ok=False,
                error="ntfy URL not configured",
            )
        subject, body = build_digest_text(entries, public_url=public_url, is_test=is_test)
        click_url = entries[0].url if len(entries) == 1 else public_url.rstrip("/")
        headers: dict[str, str] = {
            "Title": subject,
            "Priority": self._priority,
            "Click": click_url,
            "Markdown": "yes",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"

        owns_client = self._http_client is None
        client = self._http_client or httpx.Client(timeout=self._timeout_seconds)
        try:
            resp = client.post(
                self._url,
                headers=headers,
                content=body.encode("utf-8"),
                timeout=self._timeout_seconds,
            )
            if resp.status_code >= 400:
                return NotificationChannelResult(
                    channel="ntfy",
                    ok=False,
                    error=f"ntfy returned HTTP {resp.status_code}",
                )
            return NotificationChannelResult(
                channel="ntfy",
                ok=True,
                detail=f"Delivered via ntfy (HTTP {resp.status_code})",
            )
        except Exception as exc:
            return NotificationChannelResult(
                channel="ntfy",
                ok=False,
                error=f"ntfy delivery error: {exc}",
            )
        finally:
            if owns_client:
                client.close()
