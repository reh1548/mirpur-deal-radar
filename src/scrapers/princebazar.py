"""Prince Bazar offers API adapter grounded in tests/fixtures/princebazar_sample.json."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any, ClassVar, Optional
from urllib.parse import quote

import httpx
from pydantic import ValidationError

from src.models import RawProduct, StoreId
from src.scrapers.base import BaseAdapter

logger = logging.getLogger(__name__)

PRINCEBAZAR_BASE_URL = "https://princebazarbd.com"
PRINCEBAZAR_API_BASE_URL = "https://ba.princebazarbd.com/api"
PRINCEBAZAR_MEDIA_BASE_URL = "https://ba.princebazarbd.com/admin"
PRINCEBAZAR_SEARCH_BASE_URL = f"{PRINCEBAZAR_API_BASE_URL}/global-search"
PRINCEBAZAR_DEFAULT_BRANCH_ID = 1  # Mirpur 1, Block-B: Paradise Plaza
PRINCEBAZAR_OFFER_ENDPOINTS: tuple[str, ...] = (
    "/products/discountItem",
    "/products/monthlyOffer",
    "/products/flash-sale",
)
PRINCEBAZAR_OFFER_URLS: tuple[str, ...] = tuple(
    f"{PRINCEBAZAR_API_BASE_URL}{ep}" for ep in PRINCEBAZAR_OFFER_ENDPOINTS
)

_PRINCEBAZAR_HEADERS: dict[str, str] = {
    "Referer": f"{PRINCEBAZAR_BASE_URL}/",
    "Origin": PRINCEBAZAR_BASE_URL,
}


def _to_positive_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _extract_in_stock(item: Mapping[str, Any]) -> bool:
    status_raw = item.get("stock_status")
    if isinstance(status_raw, str) and status_raw.strip():
        return status_raw.strip().casefold() == "in stock"

    qty_raw = item.get("stock_qty")
    if qty_raw is None or isinstance(qty_raw, bool):
        return False
    try:
        return float(qty_raw) > 0.0
    except (TypeError, ValueError):
        return False


def _extract_url(item: Mapping[str, Any]) -> str:
    slug = item.get("slug")
    if isinstance(slug, str) and slug.strip():
        return f"{PRINCEBAZAR_BASE_URL}/product/{slug.strip().lstrip('/')}"
    return f"{PRINCEBAZAR_BASE_URL}/discount-items"


def _extract_image_url(item: Mapping[str, Any]) -> Optional[str]:
    raw_image = item.get("ItemImage")
    if not isinstance(raw_image, str) or not raw_image.strip():
        return None
    cleaned = raw_image.strip()
    if cleaned.startswith(("http://", "https://")):
        return cleaned
    return f"{PRINCEBAZAR_MEDIA_BASE_URL}/{cleaned.lstrip('/')}"


class PrinceBazarAdapter(BaseAdapter):
    """Scraper adapter for Prince Bazar's public JSON offer endpoints."""

    store_id: ClassVar[StoreId] = "princebazar"

    def __init__(
        self,
        *,
        offer_urls: Sequence[str] = PRINCEBAZAR_OFFER_URLS,
        search_base_url: str = PRINCEBAZAR_SEARCH_BASE_URL,
        branch_id: int = PRINCEBAZAR_DEFAULT_BRANCH_ID,
        headers: Optional[Mapping[str, str]] = None,
        **kwargs: Any,
    ) -> None:
        urls = tuple(offer_urls)
        if not urls:
            raise ValueError("offer_urls must not be empty")
        if branch_id < 1:
            raise ValueError("branch_id must be >= 1")
        merged_headers = dict(_PRINCEBAZAR_HEADERS)
        if headers:
            merged_headers.update(headers)
        super().__init__(headers=merged_headers, **kwargs)
        self.offer_urls = urls
        self.search_base_url = search_base_url
        self.branch_id = branch_id

    @classmethod
    def _parse_product(
        cls, item: Any, *, scraped_at: datetime
    ) -> Optional[RawProduct]:
        if not isinstance(item, Mapping):
            logger.warning("[%s] Skipping non-object product entry: %r", cls.store_id, item)
            return None

        external_id = str(item.get("ItemId") or item.get("ItemCode") or "").strip()
        if not external_id:
            logger.warning(
                "[%s] Skipping product missing ItemId/ItemCode: %r",
                cls.store_id,
                item.get("ItemName"),
            )
            return None

        name = " ".join(str(item.get("ItemName") or "").split())
        if not name:
            logger.warning("[%s] Skipping product %s with empty name", cls.store_id, external_id)
            return None

        unit_price: Optional[float] = None
        unit_scale = 1.0
        units = item.get("units")
        if isinstance(units, list) and units and isinstance(units[0], Mapping):
            first_unit = units[0]
            pivot = first_unit.get("pivot")
            if isinstance(pivot, Mapping):
                unit_price = _to_positive_float(pivot.get("price"))
            parsed_scale = _to_positive_float(first_unit.get("discount_scale"))
            if parsed_scale is not None:
                unit_scale = parsed_scale

        base_price = unit_price or _to_positive_float(item.get("CurrentSellingPrice"))
        if base_price is None:
            logger.warning(
                "[%s] Skipping product %s with invalid base price",
                cls.store_id,
                external_id,
            )
            return None

        regular_price = round(base_price, 2)

        # Match Prince Bazar's frontend calculateDiscountPrice logic.
        max_pct = _to_positive_float(item.get("MaximumDiscountPercent"))
        if max_pct is not None and max_pct >= 100.0:
            max_pct = None
        max_amt = _to_positive_float(item.get("MaximumDiscountAmount"))

        pct_disc = (regular_price * max_pct / 100.0) if max_pct is not None else 0.0
        amt_disc = (max_amt * unit_scale) if max_amt is not None else 0.0
        if pct_disc > 0 and amt_disc > 0:
            discount = min(pct_disc, amt_disc)
        else:
            discount = pct_disc or amt_disc

        sale_price = round(regular_price - discount, 2)
        if sale_price <= 0 or sale_price > regular_price:
            logger.warning(
                "[%s] Skipping product %s with invalid price pair (regular=%s, sale=%s)",
                cls.store_id,
                external_id,
                regular_price,
                sale_price,
            )
            return None

        try:
            return RawProduct(
                store_id=cls.store_id,
                external_id=external_id,
                name=name,
                regular_price=regular_price,
                sale_price=sale_price,
                in_stock=_extract_in_stock(item),
                url=_extract_url(item),
                image_url=_extract_image_url(item),
                scraped_at=scraped_at,
            )
        except ValidationError as exc:
            logger.warning(
                "[%s] Skipping invalid product %s: %s",
                cls.store_id,
                external_id,
                exc,
            )
            return None

    @classmethod
    def parse_payload(
        cls,
        payload: Any,
        *,
        scraped_at: Optional[datetime] = None,
    ) -> list[RawProduct]:
        """Parse a Prince Bazar offers API JSON response into validated RawProduct models."""
        if (
            not isinstance(payload, Mapping)
            or payload.get("success") is False
            or not isinstance(payload.get("data"), list)
        ):
            raise ValueError(
                "Unexpected Prince Bazar API payload: expected object with 'data' list"
            )

        timestamp = (
            scraped_at if scraped_at is not None else datetime.now(timezone.utc)
        )
        parsed: list[RawProduct] = []
        for item in payload["data"]:
            product = cls._parse_product(item, scraped_at=timestamp)
            if product is not None:
                parsed.append(product)
        return parsed

    @classmethod
    def parse_search_payload(
        cls,
        payload: Any,
        *,
        scraped_at: Optional[datetime] = None,
    ) -> list[RawProduct]:
        """Parse a Prince Bazar /global-search JSON response into RawProduct models."""
        if (
            not isinstance(payload, Mapping)
            or payload.get("success") is False
            or not isinstance(payload.get("data"), Mapping)
            or not isinstance(payload["data"].get("products"), list)
        ):
            raise ValueError(
                "Unexpected Prince Bazar search API payload: expected object with 'data.products' list"
            )

        timestamp = (
            scraped_at if scraped_at is not None else datetime.now(timezone.utc)
        )
        parsed: list[RawProduct] = []
        for item in payload["data"]["products"]:
            product = cls._parse_product(item, scraped_at=timestamp)
            if product is not None:
                parsed.append(product)
        return parsed

    def search_query(
        self,
        query: str,
        *,
        scraped_at: Optional[datetime] = None,
    ) -> list[RawProduct]:
        """Fetch page 1 of Prince Bazar's public /global-search API for ``query``."""
        encoded = quote(query.strip(), safe="")
        url = f"{self.search_base_url.rstrip('/')}/{encoded}"
        payload = self.get_json(url, params={"branch_id": self.branch_id})
        return self.parse_search_payload(payload, scraped_at=scraped_at)

    def scrape(self) -> list[RawProduct]:
        """Fetch all configured Prince Bazar offer endpoints and deduplicate products."""
        scraped_at = datetime.now(timezone.utc)
        collected: list[RawProduct] = []
        index_by_id: dict[str, int] = {}
        succeeded_endpoints = 0
        last_error: Optional[Exception] = None

        for url in self.offer_urls:
            try:
                payload = self.get_json(url, params={"branch_id": self.branch_id})
                endpoint_products = self.parse_payload(payload, scraped_at=scraped_at)
                for product in endpoint_products:
                    existing_idx = index_by_id.get(product.external_id)
                    if existing_idx is None:
                        index_by_id[product.external_id] = len(collected)
                        collected.append(product)
                    else:
                        existing = collected[existing_idx]
                        existing_disc = existing.regular_price - existing.sale_price
                        new_disc = product.regular_price - product.sale_price
                        if new_disc > existing_disc:
                            collected[existing_idx] = product
                succeeded_endpoints += 1
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                logger.warning(
                    "[%s] Endpoint %s failed (%s: %s); continuing",
                    self.store_id,
                    url,
                    type(exc).__name__,
                    exc,
                )

        if succeeded_endpoints == 0 and last_error is not None:
            raise last_error

        return collected


PrinceBazarScraper = PrinceBazarAdapter
