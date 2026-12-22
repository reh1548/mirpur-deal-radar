"""Unimart Online API adapter grounded in tests/fixtures/unimart_sample.json."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, ClassVar, Optional

from pydantic import ValidationError

from src.models import RawProduct, StoreId
from src.scrapers.base import BaseAdapter

logger = logging.getLogger(__name__)

UNIMART_BASE_URL = "https://www.unimart.online"
UNIMART_API_BASE_URL = "https://myadmin.unimart.online/api/v1"
UNIMART_DISCOUNTED_URL = f"{UNIMART_API_BASE_URL}/items/discounted2"
UNIMART_SEARCH_URL = f"{UNIMART_API_BASE_URL}/items/search"
UNIMART_DEFAULT_ZONE_ID = "[1]"  # Dhaka Zone
UNIMART_DEFAULT_MODULE_ID = 1  # Unimart Grocery
UNIMART_DEFAULT_STORE_ID = 1  # Gulshan-2 flagship hub (online-only from Mirpur)
DEFAULT_DEALS_LIMIT = 500
DEFAULT_SEARCH_LIMIT = 50
DEFAULT_MAX_PAGES = 5

_UNIMART_HEADERS: dict[str, str] = {
    "Origin": UNIMART_BASE_URL,
    "Referer": f"{UNIMART_BASE_URL}/",
}


def _to_positive_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _to_non_negative_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= 0 else None


def _extract_in_stock(item: Mapping[str, Any]) -> bool:
    status = item.get("status", 1)
    if not isinstance(status, bool) and status is not None:
        try:
            if int(status) == 0:
                return False
        except (TypeError, ValueError):
            pass
    elif status is False:
        return False

    raw_stock = item.get("stock")
    if raw_stock is None or isinstance(raw_stock, bool):
        return False
    try:
        return float(raw_stock) > 0.0
    except (TypeError, ValueError):
        return False


def _compute_sale_price(
    regular_price: float, discount_raw: Any, discount_type_raw: Any
) -> float:
    discount = _to_positive_float(discount_raw)
    if discount is None:
        return regular_price

    discount_type = str(discount_type_raw or "").strip().casefold()
    if discount_type == "percent":
        if 0.0 < discount < 100.0:
            return round(regular_price * (1.0 - discount / 100.0), 2)
        return regular_price

    if discount_type == "amount":
        if 0.0 < discount < regular_price:
            return round(regular_price - discount, 2)
        return regular_price

    return regular_price


class UnimartAdapter(BaseAdapter):
    """Scraper adapter for Unimart Online's 6amMart JSON endpoints."""

    store_id: ClassVar[StoreId] = "unimart"

    def __init__(
        self,
        *,
        discounted_url: str = UNIMART_DISCOUNTED_URL,
        search_url: str = UNIMART_SEARCH_URL,
        zone_id: str = UNIMART_DEFAULT_ZONE_ID,
        module_id: int = UNIMART_DEFAULT_MODULE_ID,
        unimart_store_id: int = UNIMART_DEFAULT_STORE_ID,
        deals_limit: int = DEFAULT_DEALS_LIMIT,
        search_limit: int = DEFAULT_SEARCH_LIMIT,
        max_pages: int = DEFAULT_MAX_PAGES,
        headers: Optional[Mapping[str, str]] = None,
        **kwargs: Any,
    ) -> None:
        if deals_limit < 1:
            raise ValueError("deals_limit must be >= 1")
        if search_limit < 1:
            raise ValueError("search_limit must be >= 1")
        if max_pages < 1:
            raise ValueError("max_pages must be >= 1")
        if unimart_store_id < 1:
            raise ValueError("unimart_store_id must be >= 1")
        if module_id < 1:
            raise ValueError("module_id must be >= 1")

        merged_headers = dict(_UNIMART_HEADERS)
        merged_headers.update(
            {
                "zoneId": zone_id,
                "moduleId": str(module_id),
                "storeId": str(unimart_store_id),
            }
        )
        if headers:
            merged_headers.update(headers)
        super().__init__(headers=merged_headers, **kwargs)
        self.discounted_url = discounted_url
        self.search_url = search_url
        self.zone_id = zone_id
        self.module_id = module_id
        self.unimart_store_id = unimart_store_id
        self.deals_limit = deals_limit
        self.search_limit = search_limit
        self.max_pages = max_pages

    @classmethod
    def _parse_product(
        cls, item: Any, *, scraped_at: datetime
    ) -> Optional[RawProduct]:
        if not isinstance(item, Mapping):
            logger.warning(
                "[%s] Skipping non-object product entry: %r", cls.store_id, item
            )
            return None

        external_id = str(item.get("id") or "").strip()
        if not external_id:
            logger.warning(
                "[%s] Skipping product missing id: %r",
                cls.store_id,
                item.get("name"),
            )
            return None

        name = " ".join(str(item.get("name") or "").split())
        if not name:
            logger.warning(
                "[%s] Skipping product %s with empty name", cls.store_id, external_id
            )
            return None

        raw_regular = _to_positive_float(item.get("price"))
        if raw_regular is None:
            logger.warning(
                "[%s] Skipping product %s with invalid price: %r",
                cls.store_id,
                external_id,
                item.get("price"),
            )
            return None

        regular_price = round(raw_regular, 2)
        sale_price = _compute_sale_price(
            regular_price, item.get("discount"), item.get("discount_type")
        )
        if sale_price <= 0 or sale_price > regular_price:
            logger.warning(
                "[%s] Skipping product %s with invalid price pair (regular=%s, sale=%s)",
                cls.store_id,
                external_id,
                regular_price,
                sale_price,
            )
            return None

        raw_img = item.get("image_full_url")
        image_url = (
            raw_img.strip() if isinstance(raw_img, str) and raw_img.strip() else None
        )

        url = f"{UNIMART_BASE_URL}/item-details?id={external_id}&page=item"

        try:
            return RawProduct(
                store_id=cls.store_id,
                external_id=external_id,
                name=name,
                regular_price=regular_price,
                sale_price=sale_price,
                in_stock=_extract_in_stock(item),
                url=url,
                image_url=image_url,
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
    def _parse_products_list(
        cls,
        payload: Any,
        *,
        error_label: str,
        scraped_at: Optional[datetime] = None,
    ) -> list[RawProduct]:
        if not isinstance(payload, Mapping) or not isinstance(
            payload.get("products"), list
        ):
            raise ValueError(
                f"Unexpected {error_label}: expected object with 'products' list"
            )

        timestamp = (
            scraped_at if scraped_at is not None else datetime.now(timezone.utc)
        )
        parsed: list[RawProduct] = []
        for item in payload["products"]:
            product = cls._parse_product(item, scraped_at=timestamp)
            if product is not None:
                parsed.append(product)
        return parsed

    @classmethod
    def parse_payload(
        cls,
        payload: Any,
        *,
        scraped_at: Optional[datetime] = None,
    ) -> list[RawProduct]:
        """Parse a Unimart /items/discounted2 response into validated RawProduct models."""
        return cls._parse_products_list(
            payload,
            error_label="Unimart API payload",
            scraped_at=scraped_at,
        )

    @classmethod
    def parse_search_payload(
        cls,
        payload: Any,
        *,
        scraped_at: Optional[datetime] = None,
    ) -> list[RawProduct]:
        """Parse a Unimart /items/search response into validated RawProduct models."""
        return cls._parse_products_list(
            payload,
            error_label="Unimart search API payload",
            scraped_at=scraped_at,
        )

    def search_query(
        self,
        query: str,
        *,
        scraped_at: Optional[datetime] = None,
    ) -> list[RawProduct]:
        """Fetch page 1 of Unimart Online's public search API for ``query``."""
        payload = self.get_json(
            self.search_url,
            params={
                "name": query,
                "store_id": self.unimart_store_id,
                "offset": 1,
                "limit": self.search_limit,
            },
        )
        return self.parse_search_payload(payload, scraped_at=scraped_at)

    def scrape(self) -> list[RawProduct]:
        """Fetch discounted items from Unimart Online and deduplicate by product ID."""
        scraped_at = datetime.now(timezone.utc)
        collected: list[RawProduct] = []
        seen_ids: set[str] = set()

        for page in range(1, self.max_pages + 1):
            payload = self.get_json(
                self.discounted_url,
                params={
                    "offset": page,
                    "limit": self.deals_limit,
                    "type": "all",
                },
            )
            page_products = self.parse_payload(payload, scraped_at=scraped_at)
            for product in page_products:
                if product.external_id not in seen_ids:
                    seen_ids.add(product.external_id)
                    collected.append(product)

            raw_items = payload["products"]
            if not raw_items or len(raw_items) < self.deals_limit:
                break

            total_size = _to_non_negative_float(payload.get("total_size"))
            if total_size is not None and len(seen_ids) >= int(total_size):
                break

        return collected


UnimartScraper = UnimartAdapter
