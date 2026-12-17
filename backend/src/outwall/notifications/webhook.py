"""Generic JSON webhook notification adapter."""

from __future__ import annotations

import httpx

from outwall.notifications.base import (
    DigestJobEntry,
    NotificationAdapter,
    build_digest_payload,
)
from outwall.schemas import NotificationChannelResult


class WebhookAdapter(NotificationAdapter):
    """Deliver structured JSON digests to a configured HTTP webhook endpoint."""

    channel_name = "webhook"

    def __init__(
        self,
        *,
        url: str | None,
        bearer_token: str | None = None,
        timeout_seconds: float = 15.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._url = url.strip() if url and url.strip() else None
        self._bearer_token = (
            bearer_token.strip() if bearer_token and bearer_token.strip() else None
        )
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
                channel="webhook",
                ok=False,
                error="Webhook URL not configured",
            )
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._bearer_token:
            headers["Authorization"] = f"Bearer {self._bearer_token}"
        payload = build_digest_payload(entries, public_url=public_url, is_test=is_test)

        owns_client = self._http_client is None
        client = self._http_client or httpx.Client(timeout=self._timeout_seconds)
        try:
            resp = client.post(
                self._url, headers=headers, json=payload, timeout=self._timeout_seconds
            )
            if resp.status_code >= 400:
                return NotificationChannelResult(
                    channel="webhook",
                    ok=False,
                    error=f"Webhook returned HTTP {resp.status_code}",
                )
            return NotificationChannelResult(
                channel="webhook",
                ok=True,
                detail=f"Delivered via webhook (HTTP {resp.status_code})",
            )
        except Exception as exc:
            return NotificationChannelResult(
                channel="webhook",
                ok=False,
                error=f"Webhook delivery error: {exc}",
            )
        finally:
            if owns_client:
                client.close()
