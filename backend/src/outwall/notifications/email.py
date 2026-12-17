"""SMTP email digest notification adapter."""

from __future__ import annotations

import smtplib
from collections.abc import Callable
from email.message import EmailMessage
from typing import Any

from outwall.notifications.base import (
    DigestJobEntry,
    NotificationAdapter,
    build_digest_text,
)
from outwall.schemas import NotificationChannelResult

SmtpFactory = Callable[[str, int], Any]


class EmailSmtpAdapter(NotificationAdapter):
    """Deliver plaintext digest emails over SMTP with optional STARTTLS and auth."""

    channel_name = "email"

    def __init__(
        self,
        *,
        host: str | None,
        port: int = 587,
        username: str | None = None,
        password: str | None = None,
        from_addr: str | None = None,
        to_addr: str | None = None,
        use_tls: bool = True,
        smtp_factory: SmtpFactory | None = None,
    ) -> None:
        self._host = host.strip() if host and host.strip() else None
        self._port = port
        self._username = username.strip() if username and username.strip() else None
        self._password = password if password else None
        self._from_addr = from_addr.strip() if from_addr and from_addr.strip() else None
        self._to_addr = to_addr.strip() if to_addr and to_addr.strip() else None
        self._use_tls = use_tls
        self._smtp_factory = smtp_factory

    def is_configured(self) -> bool:
        return bool(self._host and self._to_addr and (self._from_addr or self._username))

    def send(
        self,
        entries: list[DigestJobEntry],
        *,
        public_url: str,
        is_test: bool = False,
    ) -> NotificationChannelResult:
        if not self.is_configured():
            return NotificationChannelResult(
                channel="email",
                ok=False,
                error="SMTP host/from/to not configured",
            )
        assert self._host is not None
        assert self._to_addr is not None
        sender = self._from_addr or self._username or "outwall@localhost"
        recipients = [addr.strip() for addr in self._to_addr.split(",") if addr.strip()]

        subject, body = build_digest_text(entries, public_url=public_url, is_test=is_test)
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = ", ".join(recipients)
        msg.set_content(body)

        factory: SmtpFactory = self._smtp_factory or (
            lambda host, port: smtplib.SMTP(host, port, timeout=15)
        )
        try:
            with factory(self._host, self._port) as smtp:
                if self._use_tls:
                    smtp.starttls()
                if self._username and self._password:
                    smtp.login(self._username, self._password)
                smtp.send_message(msg)
            return NotificationChannelResult(
                channel="email",
                ok=True,
                detail=f"Delivered via SMTP to {len(recipients)} recipient(s)",
            )
        except Exception as exc:
            return NotificationChannelResult(
                channel="email",
                ok=False,
                error=f"SMTP delivery error: {exc}",
            )
