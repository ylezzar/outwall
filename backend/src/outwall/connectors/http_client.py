"""Thread-safe, per-host rate-limited HTTP client built on httpx."""

from __future__ import annotations

import threading
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from outwall.connectors.base import ConnectorError

_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


class PoliteHttpClient:
    """Synchronous HTTP client with per-host rate limiting and bounded retries."""

    def __init__(
        self,
        timeout_seconds: float = 20.0,
        min_interval_seconds: float = 0.25,
        max_retries: int = 3,
        backoff_base_seconds: float = 0.5,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.min_interval_seconds = min_interval_seconds
        self.max_retries = max_retries
        self.backoff_base_seconds = backoff_base_seconds
        self._lock = threading.Lock()
        self._last_request_by_host: dict[str, float] = {}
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

    def _wait_for_host_slot(self, url: str) -> None:
        if self.min_interval_seconds <= 0:
            return
        host = urlparse(url).netloc.lower()
        with self._lock:
            now = time.monotonic()
            last = self._last_request_by_host.get(host)
            if last is not None:
                elapsed = now - last
                if elapsed < self.min_interval_seconds:
                    time.sleep(self.min_interval_seconds - elapsed)
            self._last_request_by_host[host] = time.monotonic()

    def request_json(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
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
                    time.sleep(self.backoff_base_seconds * (2**attempt))
                continue

            status = response.status_code
            if status in _RETRYABLE_STATUS_CODES:
                last_error = ConnectorError(f"HTTP {status} for {url}")
                if attempt >= self.max_retries:
                    raise last_error
                if self.backoff_base_seconds > 0:
                    time.sleep(self.backoff_base_seconds * (2**attempt))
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
    ) -> Any:
        """Issue a GET request and return parsed JSON."""
        return self.request_json("GET", url, params=params, headers=headers)

    def post_json(
        self,
        url: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        """Issue a POST request with JSON payload and return parsed JSON."""
        return self.request_json(
            "POST", url, params=params, json_body=json_body, headers=headers
        )
