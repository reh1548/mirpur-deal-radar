"""Fail-isolated base adapter with polite rate limiting and retry logic."""

from __future__ import annotations

import logging
import random
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Mapping
from typing import Any, ClassVar, Literal, Optional
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

from src.models import RawProduct, StoreId

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_MIN_DELAY_SECONDS = 1.5
DEFAULT_MAX_DELAY_SECONDS = 2.5
DEFAULT_MAX_RETRIES = 2
DEFAULT_BACKOFF_BASE_SECONDS = 1.5

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

DEFAULT_HEADERS: dict[str, str] = {
    "User-Agent": DEFAULT_USER_AGENT,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}


class AdapterResult(BaseModel):
    """Fail-isolated result wrapper returned by BaseAdapter.safe_scrape()."""

    store_id: StoreId
    status: Literal["ok", "failed"]
    products: list[RawProduct] = Field(default_factory=list)
    error_message: Optional[str] = None


class BaseAdapter(ABC):
    """Abstract base class for store scrapers.

    Enforces polite per-domain rate limiting (1.5–2.5s randomized delay),
    bounded retries with exponential backoff on 5xx/timeout/transport errors,
    no retries on 4xx responses (including 403/404), and fail-isolated execution
    via :meth:`safe_scrape`.
    """

    store_id: ClassVar[StoreId]

    def __init__(
        self,
        *,
        client: Optional[httpx.Client] = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        min_delay: float = DEFAULT_MIN_DELAY_SECONDS,
        max_delay: float = DEFAULT_MAX_DELAY_SECONDS,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_base: float = DEFAULT_BACKOFF_BASE_SECONDS,
        sleep_fn: Callable[[float], None] = time.sleep,
        monotonic_fn: Callable[[], float] = time.monotonic,
        rng: Optional[random.Random] = None,
        headers: Optional[Mapping[str, str]] = None,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be > 0")
        if min_delay < 0:
            raise ValueError("min_delay must be >= 0")
        if max_delay < min_delay:
            raise ValueError("max_delay must be >= min_delay")
        if max_retries < 0:
            raise ValueError("max_retries must be >= 0")
        if backoff_base < 0:
            raise ValueError("backoff_base must be >= 0")

        self.timeout = timeout
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self._sleep_fn = sleep_fn
        self._monotonic_fn = monotonic_fn
        self._rng = rng if rng is not None else random.Random()

        merged_headers = dict(DEFAULT_HEADERS)
        if headers:
            merged_headers.update(headers)
        self._default_headers = merged_headers

        if client is None:
            self._client = httpx.Client(
                timeout=timeout,
                headers=self._default_headers,
                follow_redirects=True,
            )
            self._owns_client = True
        else:
            self._client = client
            self._owns_client = False

        self._last_request_by_domain: dict[str, float] = {}

    def close(self) -> None:
        """Close the underlying httpx.Client if owned by this adapter."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> BaseAdapter:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def _wait_for_rate_limit(self, url: str) -> None:
        domain = urlparse(url).netloc.lower()
        last_ts = self._last_request_by_domain.get(domain)
        if last_ts is None:
            return

        target_delay = self._rng.uniform(self.min_delay, self.max_delay)
        elapsed = self._monotonic_fn() - last_ts
        remaining = target_delay - elapsed
        if remaining > 0:
            self._sleep_fn(remaining)

    def _merge_request_headers(
        self, headers: Optional[Mapping[str, str]]
    ) -> dict[str, str]:
        merged = dict(self._default_headers)
        if headers:
            merged.update(headers)
        return merged

    def request(
        self,
        method: str,
        url: str,
        *,
        params: Optional[Mapping[str, Any]] = None,
        headers: Optional[Mapping[str, str]] = None,
    ) -> httpx.Response:
        """Perform an HTTP request with polite rate limiting and retry policy."""
        domain = urlparse(url).netloc.lower()
        req_headers = self._merge_request_headers(headers)

        for attempt in range(self.max_retries + 1):
            if attempt == 0:
                self._wait_for_rate_limit(url)

            try:
                response = self._client.request(
                    method,
                    url,
                    params=params,
                    headers=req_headers,
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                self._last_request_by_domain[domain] = self._monotonic_fn()
                if attempt < self.max_retries:
                    backoff = self.backoff_base * (2**attempt)
                    logger.warning(
                        "[%s] %s %s failed (%s); retrying in %.2fs (attempt %d/%d)",
                        self.store_id,
                        method,
                        url,
                        type(exc).__name__,
                        backoff,
                        attempt + 1,
                        self.max_retries,
                    )
                    self._sleep_fn(backoff)
                    continue
                raise

            self._last_request_by_domain[domain] = self._monotonic_fn()

            if 400 <= response.status_code < 500:
                response.raise_for_status()

            if 500 <= response.status_code < 600:
                if attempt < self.max_retries:
                    backoff = self.backoff_base * (2**attempt)
                    logger.warning(
                        "[%s] %s %s returned HTTP %d; retrying in %.2fs (attempt %d/%d)",
                        self.store_id,
                        method,
                        url,
                        response.status_code,
                        backoff,
                        attempt + 1,
                        self.max_retries,
                    )
                    self._sleep_fn(backoff)
                    continue
                response.raise_for_status()

            response.raise_for_status()
            return response

        raise RuntimeError(f"Exhausted retries for {method} {url}")  # pragma: no cover

    def get_json(
        self,
        url: str,
        *,
        params: Optional[Mapping[str, Any]] = None,
        headers: Optional[Mapping[str, str]] = None,
    ) -> Any:
        """Issue a rate-limited GET request and decode the JSON response body."""
        response = self.request("GET", url, params=params, headers=headers)
        return response.json()

    @abstractmethod
    def scrape(self) -> list[RawProduct]:
        """Scrape products for this store and return validated RawProduct items."""

    def safe_scrape(self) -> AdapterResult:
        """Run scrape() fail-isolated, catching any error into AdapterResult."""
        try:
            products = self.scrape()
            return AdapterResult(
                store_id=self.store_id,
                status="ok",
                products=products,
                error_message=None,
            )
        except Exception as exc:
            logger.exception("[%s] Adapter scrape failed: %s", self.store_id, exc)
            return AdapterResult(
                store_id=self.store_id,
                status="failed",
                products=[],
                error_message=f"{type(exc).__name__}: {exc}",
            )


def run_adapters(adapters: Iterable[BaseAdapter]) -> list[AdapterResult]:
    """Execute each adapter with fail isolation so one failure never stops others."""
    return [adapter.safe_scrape() for adapter in adapters]
