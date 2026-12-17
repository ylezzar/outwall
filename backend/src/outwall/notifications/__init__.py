"""Digest notification adapters and deduplicated dispatch service."""

from outwall.notifications.base import (
    DigestJobEntry,
    NotificationAdapter,
    build_digest_payload,
    build_digest_text,
    format_salary_vs_floor,
)
from outwall.notifications.email import EmailSmtpAdapter
from outwall.notifications.ntfy import NtfyAdapter
from outwall.notifications.service import (
    dispatch_digest_for_user,
    get_notification_channels_status,
    send_test_notification,
)
from outwall.notifications.webhook import WebhookAdapter

__all__ = [
    "DigestJobEntry",
    "EmailSmtpAdapter",
    "NotificationAdapter",
    "NtfyAdapter",
    "WebhookAdapter",
    "build_digest_payload",
    "build_digest_text",
    "dispatch_digest_for_user",
    "format_salary_vs_floor",
    "get_notification_channels_status",
    "send_test_notification",
]
