"""HTTP client for the (undocumented) NHL web API.

Community reference: https://github.com/Zmalski/NHL-API-Reference

The client is deliberately polite: a minimum interval between requests, retries with
exponential backoff on 429/5xx and network errors, and a generic User-Agent.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

log = logging.getLogger("nhl.ingest.client")

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


@dataclass(frozen=True)
class ApiResponse:
    endpoint: str
    status: int
    data: Any


class NhlSource(Protocol):
    """Anything that can answer NHL API paths. Lets tests swap in fixtures."""

    def get(self, endpoint: str) -> ApiResponse: ...


class RetryableHttpError(Exception):
    def __init__(self, status: int, endpoint: str):
        super().__init__(f"HTTP {status} for {endpoint}")
        self.status = status


def _is_retryable(exc: BaseException) -> bool:
    return isinstance(exc, RetryableHttpError | httpx.TransportError)


class NhlApiClient:
    def __init__(
        self,
        base_url: str = "https://api-web.nhle.com/v1",
        timeout: float = 20.0,
        min_interval: float = 0.3,
        max_retries: int = 5,
        http: httpx.Client | None = None,
    ):
        self._http = http or httpx.Client(
            base_url=base_url,
            timeout=timeout,
            follow_redirects=True,  # /roster/TOR/current redirects to /roster/TOR/<season>
            headers={"User-Agent": "nhl-contract-analysis/0.1 (portfolio project)"},
        )
        self._min_interval = min_interval
        self._last_request = 0.0
        self._get_with_retry = retry(
            retry=retry_if_exception(_is_retryable),
            stop=stop_after_attempt(max_retries),
            wait=wait_exponential_jitter(initial=1, max=30),
            reraise=True,
            before_sleep=lambda rs: log.warning(
                "retrying %s (attempt %d): %s",
                rs.args[0] if rs.args else "?",
                rs.attempt_number,
                rs.outcome.exception() if rs.outcome else None,
            ),
        )(self._get_once)

    def _throttle(self) -> None:
        wait = self._min_interval - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    def _get_once(self, endpoint: str) -> ApiResponse:
        self._throttle()
        resp = self._http.get(endpoint)
        if resp.status_code in RETRYABLE_STATUS:
            raise RetryableHttpError(resp.status_code, endpoint)
        if resp.is_client_error:
            # The body says why (e.g. "Unsupported request (SEASON)"); the status alone does not.
            log.warning("HTTP %d for %s: %s", resp.status_code, endpoint, resp.text[:200])
        resp.raise_for_status()
        return ApiResponse(endpoint=endpoint, status=resp.status_code, data=resp.json())

    def get(self, endpoint: str) -> ApiResponse:
        return self._get_with_retry(endpoint)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> NhlApiClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
