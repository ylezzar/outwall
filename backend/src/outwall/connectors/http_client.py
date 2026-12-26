"""Thread-safe, per-host rate-limited HTTP client built on httpx."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from outwall.connectors.base import (
    CircuitOpenError,
    ConnectorError,
    PortalChallengeError,
    RateLimitError,
)

_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
_MAX_RETRY_AFTER_SECONDS = 30.0
_WORKDAY_BUCKET = "myworkdayjobs.com"
_WORKDAY_DOMAIN_SUFFIXES = (".myworkdayjobs.com", ".myworkdaysite.com")


class _StatelessCookies(httpx.Cookies):
    """Cookie jar that never stores Set-Cookie headers or injects Cookie headers."""

    def extract_cookies(self, response: httpx.Response) -> None:
        return None

    def set_cookie_header(self, request: httpx.Request) -> None:
        return None

    def update(self, cookies: Any = None) -> None:
        return None


def _is_cloudflare_challenge(response: httpx.Response) -> bool:
    """Return True if response indicates a Cloudflare challenge gate."""
    if response.status_code not in {403, 429}:
        return False
    mitigated = (response.headers.get("cf-mitigated") or "").lower()
    return "challenge" in mitigated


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
    """Synchronous HTTP client with per-host/domain rate limiting and circuit breaking."""

    def __init__(
        self,
        timeout_seconds: float = 20.0,
        min_interval_seconds: float = 0.25,
        max_retries: int = 3,
        backoff_base_seconds: float = 0.5,
        workday_min_interval_seconds: float | None = None,
        workday_cooldown_seconds: float = 900.0,
        workday_circuit_threshold: int = 2,
        sleep_fn: Callable[[float], None] | None = None,
        monotonic_fn: Callable[[], float] | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.min_interval_seconds = min_interval_seconds
        self.workday_min_interval_seconds = (
            workday_min_interval_seconds
            if workday_min_interval_seconds is not None
            else (2.5 if min_interval_seconds > 0 else 0.0)
        )
        self.workday_cooldown_seconds = max(0.0, workday_cooldown_seconds)
        self.workday_circuit_threshold = max(1, workday_circuit_threshold)
        self.max_retries = max_retries
        self.backoff_base_seconds = backoff_base_seconds
        self._sleep = sleep_fn or time.sleep
        self._monotonic = monotonic_fn or time.monotonic
        self._lock = threading.Lock()
        self._last_request_by_host: dict[str, float] = {}
        self._cooldown_until_by_bucket: dict[str, float] = {}
        self._host_cooldown_until: dict[str, float] = {}
        self._bucket_circuit_until: dict[str, float] = {}
        self._bucket_failed_hosts: dict[str, dict[str, float]] = {}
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
        # httpx.Client wraps the cookies argument in a fresh httpx.Cookies instance,
        # so swap the jar post-init to guarantee thread-safe stateless cookie isolation.
        self._client._cookies = _StatelessCookies()

    def close(self) -> None:
        """Close the underlying httpx client."""
        self._client.close()

    def _rate_limit_bucket(self, url: str) -> tuple[str, float]:
        host = urlparse(url).netloc.lower()
        if any(host.endswith(suffix) for suffix in _WORKDAY_DOMAIN_SUFFIXES):
            return (
                _WORKDAY_BUCKET,
                max(self.min_interval_seconds, self.workday_min_interval_seconds),
            )
        return (host, self.min_interval_seconds)

    def _check_circuit(self, url: str, *, bypass_circuit: bool) -> None:
        if bypass_circuit:
            return
        host = urlparse(url).netloc.lower()
        bucket, _ = self._rate_limit_bucket(url)
        with self._lock:
            now = self._monotonic()
            bucket_until = self._bucket_circuit_until.get(bucket, 0.0)
            if bucket_until > now:
                remaining = bucket_until - now
                raise CircuitOpenError(
                    f"Circuit open for {bucket} ({remaining:.0f}s remaining); skipping {url}"
                )
            host_until = self._host_cooldown_until.get(host, 0.0)
            if host_until > now:
                remaining = host_until - now
                raise CircuitOpenError(
                    f"Host cooldown active for {host} ({remaining:.0f}s remaining); skipping {url}"
                )

    def _record_host_throttle(
        self, url: str, *, retry_after: float | None, is_challenge: bool
    ) -> float:
        host = urlparse(url).netloc.lower()
        bucket, _ = self._rate_limit_bucket(url)
        with self._lock:
            now = self._monotonic()
            if bucket == _WORKDAY_BUCKET or is_challenge:
                cooldown = max(retry_after or 0.0, self.workday_cooldown_seconds)
            else:
                cooldown = retry_after or 0.0

            if cooldown > 0:
                expiry = now + cooldown
                self._host_cooldown_until[host] = max(
                    self._host_cooldown_until.get(host, 0.0), expiry
                )
                if bucket != host:
                    failed_hosts = self._bucket_failed_hosts.setdefault(bucket, {})
                    expired = [h for h, exp in failed_hosts.items() if exp <= now]
                    for h in expired:
                        del failed_hosts[h]
                    failed_hosts[host] = max(failed_hosts.get(host, 0.0), expiry)
                    if len(failed_hosts) >= self.workday_circuit_threshold:
                        self._bucket_circuit_until[bucket] = max(
                            self._bucket_circuit_until.get(bucket, 0.0), expiry
                        )
            return cooldown

    def _record_host_success(self, url: str) -> None:
        host = urlparse(url).netloc.lower()
        bucket, _ = self._rate_limit_bucket(url)
        with self._lock:
            now = self._monotonic()
            self._host_cooldown_until.pop(host, None)
            failed_hosts = self._bucket_failed_hosts.get(bucket)
            if failed_hosts is not None:
                failed_hosts.pop(host, None)
                expired = [h for h, exp in failed_hosts.items() if exp <= now]
                for h in expired:
                    del failed_hosts[h]
                if len(failed_hosts) < self.workday_circuit_threshold:
                    self._bucket_circuit_until.pop(bucket, None)

    def _wait_for_host_slot(
        self, url: str, *, min_interval_override: float | None = None
    ) -> None:
        bucket, min_interval = self._rate_limit_bucket(url)
        if self.min_interval_seconds > 0 and min_interval_override is not None:
            min_interval = max(min_interval, min_interval_override)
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

    def _send_with_retries(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        retry_429: bool = True,
        bypass_circuit: bool = False,
        min_interval_seconds: float | None = None,
    ) -> httpx.Response:
        """Perform an HTTP request with pacing, challenge fail-fast, and retries."""
        self._check_circuit(url, bypass_circuit=bypass_circuit)
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._wait_for_host_slot(url, min_interval_override=min_interval_seconds)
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
            if _is_cloudflare_challenge(response):
                retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                self._record_host_throttle(url, retry_after=retry_after, is_challenge=True)
                raise PortalChallengeError(
                    f"Blocked by Cloudflare challenge (HTTP {status}, "
                    f"cf-mitigated: challenge) for {url}",
                    status_code=status,
                )

            if status in _RETRYABLE_STATUS_CODES:
                retry_after = (
                    _parse_retry_after(response.headers.get("Retry-After"))
                    if status == 429
                    else None
                )
                if status == 429:
                    suffix = f" (Retry-After: {retry_after:.0f}s)" if retry_after else ""
                    last_error = RateLimitError(f"HTTP 429 for {url}{suffix}", status_code=status)
                else:
                    last_error = ConnectorError(f"HTTP {status} for {url}", status_code=status)

                if retry_after is not None and retry_after > 0:
                    bucket, _ = self._rate_limit_bucket(url)
                    with self._lock:
                        self._cooldown_until_by_bucket[bucket] = max(
                            self._cooldown_until_by_bucket.get(bucket, 0.0),
                            self._monotonic() + retry_after,
                        )
                if status == 429 and (not retry_429 or attempt >= self.max_retries):
                    self._record_host_throttle(
                        url, retry_after=retry_after, is_challenge=False
                    )
                    raise last_error
                if attempt >= self.max_retries:
                    raise last_error
                if retry_after is not None:
                    delay = retry_after
                elif status == 429 and self.backoff_base_seconds > 0:
                    delay = min(
                        _MAX_RETRY_AFTER_SECONDS,
                        max(2.0, self.backoff_base_seconds * 4) * (2**attempt),
                    )
                else:
                    delay = self.backoff_base_seconds * (2**attempt)
                if delay > 0:
                    self._sleep(delay)
                continue

            if 400 <= status < 500:
                raise ConnectorError(f"HTTP {status} for {url}", status_code=status)

            if status >= 500:
                raise ConnectorError(f"HTTP {status} for {url}", status_code=status)

            return response

        raise ConnectorError(f"Request failed for {url}: {last_error}")

    def request_json(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        retry_429: bool = True,
        bypass_circuit: bool = False,
        min_interval_seconds: float | None = None,
    ) -> Any:
        """Perform an HTTP request and parse JSON, retrying transient empty/bad payloads."""
        for json_attempt in range(self.max_retries + 1):
            response = self._send_with_retries(
                method,
                url,
                params=params,
                json_body=json_body,
                headers=headers,
                retry_429=retry_429,
                bypass_circuit=bypass_circuit,
                min_interval_seconds=min_interval_seconds,
            )
            try:
                parsed = response.json()
            except ValueError as exc:
                content_type = response.headers.get("content-type") or "unknown"
                body_len = len(response.content)
                is_empty = not response.content.strip()
                is_json_type = "json" in content_type.lower()
                can_retry = json_attempt < self.max_retries and (
                    is_empty or is_json_type or json_attempt == 0
                )
                if can_retry:
                    if self.backoff_base_seconds > 0:
                        self._sleep(self.backoff_base_seconds * (2**json_attempt))
                    continue
                raise ConnectorError(
                    f"Invalid JSON response from {url} "
                    f"(HTTP {response.status_code}, content-type: {content_type}, "
                    f"{body_len} bytes): {exc}",
                    status_code=response.status_code,
                ) from exc

            self._record_host_success(url)
            return parsed

        raise ConnectorError(f"Request failed for {url}: empty JSON retry loop exited")

    def get_text(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        retry_429: bool = True,
        bypass_circuit: bool = False,
        min_interval_seconds: float | None = None,
    ) -> str:
        """Issue a GET request and return decoded response text."""
        response = self._send_with_retries(
            "GET",
            url,
            params=params,
            headers=headers,
            retry_429=retry_429,
            bypass_circuit=bypass_circuit,
            min_interval_seconds=min_interval_seconds,
        )
        self._record_host_success(url)
        return response.text

    @contextmanager
    def stream_bytes(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        bypass_circuit: bool = False,
        chunk_size: int = 65536,
    ) -> Iterator[Iterator[bytes]]:
        """Stream GET response bytes with pacing, cookie isolation, and challenge fail-fast."""
        self._check_circuit(url, bypass_circuit=bypass_circuit)
        self._wait_for_host_slot(url)
        try:
            with self._client.stream("GET", url, params=params, headers=headers) as response:
                status = response.status_code
                if _is_cloudflare_challenge(response):
                    retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                    self._record_host_throttle(
                        url, retry_after=retry_after, is_challenge=True
                    )
                    raise PortalChallengeError(
                        f"Blocked by Cloudflare challenge (HTTP {status}, "
                        f"cf-mitigated: challenge) for {url}",
                        status_code=status,
                    )
                if status == 429:
                    retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                    self._record_host_throttle(
                        url, retry_after=retry_after, is_challenge=False
                    )
                    suffix = f" (Retry-After: {retry_after:.0f}s)" if retry_after else ""
                    raise RateLimitError(f"HTTP 429 for {url}{suffix}", status_code=status)
                if status >= 400:
                    raise ConnectorError(f"HTTP {status} for {url}", status_code=status)

                self._record_host_success(url)
                yield response.iter_bytes(chunk_size=chunk_size)
        except (httpx.TimeoutException, httpx.ConnectError, httpx.TransportError) as exc:
            raise ConnectorError(f"Network error streaming {url}: {exc}") from exc

    def get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        retry_429: bool = True,
        bypass_circuit: bool = False,
        min_interval_seconds: float | None = None,
    ) -> Any:
        """Issue a GET request and return parsed JSON."""
        return self.request_json(
            "GET",
            url,
            params=params,
            headers=headers,
            retry_429=retry_429,
            bypass_circuit=bypass_circuit,
            min_interval_seconds=min_interval_seconds,
        )

    def post_json(
        self,
        url: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        retry_429: bool = True,
        bypass_circuit: bool = False,
        min_interval_seconds: float | None = None,
    ) -> Any:
        """Issue a POST request with JSON payload and return parsed JSON."""
        return self.request_json(
            "POST",
            url,
            params=params,
            json_body=json_body,
            headers=headers,
            retry_429=retry_429,
            bypass_circuit=bypass_circuit,
            min_interval_seconds=min_interval_seconds,
        )
