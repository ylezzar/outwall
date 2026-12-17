"""Thread-safe, per-host rate-limited HTTP client built on httpx."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from outwall.connectors.base import ConnectorError

_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
_MAX_RETRY_AFTER_SECONDS = 30.0


def _parse_retry_after(header_value: str | None) -> float | None:
    """Parse Retry-After seconds or HTTP-date into a bounded delay in seconds."""
    if not header_value:
        return None
    cleaned = header_value.strip()
    if not cleaned:
        return None
    try:
        seconds = float(cleaned)
        return max(0.0, min(_MAX_RETRY_AFTER_SECONDS, seconds))
    except ValueError:
        pass
    try:
        target = parsedate_to_datetime(cleaned)
    except (TypeError, ValueError):
        return None
    if target.tzinfo is None:
        target = target.replace(tzinfo=UTC)
    delta = (target - datetime.now(UTC)).total_seconds()
    return max(0.0, min(_MAX_RETRY_AFTER_SECONDS, delta))


class PoliteHttpClient:
    """Synchronous HTTP client with per-host/domain rate limiting and bounded retries."""

    def __init__(
        self,
        timeout_seconds: float = 20.0,
        min_interval_seconds: float = 0.25,
        max_retries: int = 3,
        backoff_base_seconds: float = 0.5,
        workday_min_interval_seconds: float | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        monotonic_fn: Callable[[], float] | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.min_interval_seconds = min_interval_seconds
        self.workday_min_interval_seconds = (
            workday_min_interval_seconds
            if workday_min_interval_seconds is not None
            else (1.5 if min_interval_seconds > 0 else 0.0)
        )
        self.max_retries = max_retries
        self.backoff_base_seconds = backoff_base_seconds
        self._sleep = sleep_fn or time.sleep
        self._monotonic = monotonic_fn or time.monotonic
        self._lock = threading.Lock()
        self._last_request_by_host: dict[str, float] = {}
        self._cooldown_until_by_bucket: dict[str, float] = {}
        self._client = httpx.Client(
            timeout=timeout_seconds,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
                "Accept": "application/json",
            },
            transport=transport,
            follow_redirects=True,
        )

    def close(self) -> None:
        """Close the underlying httpx client."""
        self._client.close()

    def _rate_limit_bucket(self, url: str) -> tuple[str, float]:
        host = urlparse(url).netloc.lower()
        if host == "myworkdayjobs.com" or host.endswith(".myworkdayjobs.com"):
            return (
                "myworkdayjobs.com",
                max(self.min_interval_seconds, self.workday_min_interval_seconds),
            )
        return (host, self.min_interval_seconds)

    def _wait_for_host_slot(self, url: str) -> None:
        bucket, min_interval = self._rate_limit_bucket(url)
        with self._lock:
            now = self._monotonic()
            wait_until = now
            last = self._last_request_by_host.get(bucket)
            if last is not None and min_interval > 0:
                wait_until = max(wait_until, last + min_interval)
            cooldown_until = self._cooldown_until_by_bucket.get(bucket)
            if cooldown_until is not None:
                wait_until = max(wait_until, cooldown_until)
            if wait_until > now:
                self._sleep(wait_until - now)
            self._last_request_by_host[bucket] = self._monotonic()

    def request_json(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        retry_429: bool = True,
    ) -> Any:
        """Perform an HTTP request and parse JSON, failing fast on non-retryable 4xx."""
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._wait_for_host_slot(url)
            try:
                response = self._client.request(
                    method=method,
                    url=url,
                    params=params,
                    json=json_body,
                    headers=headers,
                )
            except (httpx.TimeoutException, httpx.ConnectError, httpx.TransportError) as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    raise ConnectorError(
                        f"Network error requesting {url}: {exc}"
                    ) from exc
                if self.backoff_base_seconds > 0:
                    self._sleep(self.backoff_base_seconds * (2**attempt))
                continue

            status = response.status_code
            if status in _RETRYABLE_STATUS_CODES:
                last_error = ConnectorError(f"HTTP {status} for {url}")
                retry_after = (
                    _parse_retry_after(response.headers.get("Retry-After"))
                    if status == 429
                    else None
                )
                if retry_after is not None and retry_after > 0:
                    bucket, _ = self._rate_limit_bucket(url)
                    with self._lock:
                        self._cooldown_until_by_bucket[bucket] = max(
                            self._cooldown_until_by_bucket.get(bucket, 0.0),
                            self._monotonic() + retry_after,
                        )
                if status == 429 and not retry_429:
                    raise last_error
                if attempt >= self.max_retries:
                    raise last_error
                delay = (
                    retry_after
                    if retry_after is not None
                    else (self.backoff_base_seconds * (2**attempt))
                )
                if delay > 0:
                    self._sleep(delay)
                continue

            if 400 <= status < 500:
                raise ConnectorError(f"HTTP {status} for {url}")

            if status >= 500:
                raise ConnectorError(f"HTTP {status} for {url}")

            try:
                return response.json()
            except ValueError as exc:
                raise ConnectorError(f"Invalid JSON response from {url}: {exc}") from exc

        raise ConnectorError(f"Request failed for {url}: {last_error}")

    def get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        retry_429: bool = True,
    ) -> Any:
        """Issue a GET request and return parsed JSON."""
        return self.request_json(
            "GET", url, params=params, headers=headers, retry_429=retry_429
        )

    def post_json(
        self,
        url: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        retry_429: bool = True,
    ) -> Any:
        """Issue a POST request with JSON payload and return parsed JSON."""
        return self.request_json(
            "POST",
            url,
            params=params,
            json_body=json_body,
            headers=headers,
            retry_429=retry_429,
        )
