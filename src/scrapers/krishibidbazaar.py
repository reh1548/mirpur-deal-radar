"""Krishibid Bazaar API adapter grounded in tests/fixtures/krishibidbazaar_sample.json."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, ClassVar, Optional
from urllib.parse import quote

from pydantic import ValidationError

from src.engine.normalizer import parse_unit
from src.models import RawProduct, StoreId
from src.scrapers.base import BaseAdapter

logger = logging.getLogger(__name__)

KRISHIBID_BASE_URL = "https://krishibidbazaar.com"
KRISHIBID_API_BASE_URL = "https://admin.krishibidbazaar.com/api-resources-x2020"
KRISHIBID_MEDIA_BASE_URL = "https://admin.krishibidbazaar.com/storage/app/product"
KRISHIBID_OFFERS_BASE_URL = f"{KRISHIBID_API_BASE_URL}/category/offers"
KRISHIBID_SEARCH_BASE_URL = f"{KRISHIBID_API_BASE_URL}/search"
KRISHIBID_DEFAULT_WAREHOUSE_ID = 30  # Kazipara, Begum Rokeya Sarani (serves Mirpur)
DEFAULT_MAX_PAGES = 10

_NON_MEASURABLE_UNITS = frozenset(
    {"each", "bundle", "bundles", "pack", "packs", "packet", "packets"}
)

_KRISHIBID_HEADERS: dict[str, str] = {
    "Origin": KRISHIBID_BASE_URL,
    "Referer": f"{KRISHIBID_BASE_URL}/",
}


def _to_positive_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _to_positive_int(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _format_product_name(item: Mapping[str, Any]) -> str:
    base_name = " ".join(str(item.get("name") or "").split())
    if not base_name:
        return ""

    qty_val, unit_val = parse_unit(base_name)
    if qty_val is not None and unit_val is not None:
        return base_name

    raw_qty = _to_positive_float(item.get("qty"))
    raw_unit = " ".join(str(item.get("qty_unit") or "").split())
    if (
        raw_qty is not None
        and raw_unit
        and raw_unit.casefold() not in _NON_MEASURABLE_UNITS
    ):
        qty_str = str(int(raw_qty)) if raw_qty.is_integer() else f"{raw_qty:g}"
        return f"{base_name} {qty_str} {raw_unit}"

    return base_name


def _extract_in_stock(item: Mapping[str, Any]) -> bool:
    # Note: Krishibid's `stock_qty` field stays "available" even when out of stock.
    return str(item.get("stock") or "").strip().casefold() == "stock in"


def _extract_url(item: Mapping[str, Any]) -> str:
    slug = str(item.get("slug") or "").strip().strip("/")
    if slug:
        return f"{KRISHIBID_BASE_URL}/product/{slug}"
    return f"{KRISHIBID_BASE_URL}/category/offers"


def _extract_image_url(item: Mapping[str, Any]) -> Optional[str]:
    raw_thumb = item.get("thumbnail")
    if not isinstance(raw_thumb, str) or not raw_thumb.strip():
        return None
    cleaned = raw_thumb.strip()
    if cleaned.startswith(("http://", "https://")):
        return cleaned
    return f"{KRISHIBID_MEDIA_BASE_URL}/{cleaned.lstrip('/')}"


class KrishibidBazaarAdapter(BaseAdapter):
    """Scraper adapter for Krishibid Bazaar's public JSON API."""

    store_id: ClassVar[StoreId] = "krishibidbazaar"

    def __init__(
        self,
        *,
        offers_base_url: str = KRISHIBID_OFFERS_BASE_URL,
        search_base_url: str = KRISHIBID_SEARCH_BASE_URL,
        warehouse_id: int = KRISHIBID_DEFAULT_WAREHOUSE_ID,
        max_pages: int = DEFAULT_MAX_PAGES,
        headers: Optional[Mapping[str, str]] = None,
        **kwargs: Any,
    ) -> None:
        if warehouse_id < 1:
            raise ValueError("warehouse_id must be >= 1")
        if max_pages < 1:
            raise ValueError("max_pages must be >= 1")

        merged_headers = dict(_KRISHIBID_HEADERS)
        if headers:
            merged_headers.update(headers)
        super().__init__(headers=merged_headers, **kwargs)
        self.offers_base_url = offers_base_url
        self.search_base_url = search_base_url
        self.warehouse_id = warehouse_id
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

        external_id = str(item.get("_id") or item.get("code") or "").strip()
        if not external_id:
            logger.warning(
                "[%s] Skipping product missing _id and code: %r",
                cls.store_id,
                item.get("name"),
            )
            return None

        name = _format_product_name(item)
        if not name:
            logger.warning(
                "[%s] Skipping product %s with empty name", cls.store_id, external_id
            )
            return None

        raw_regular = _to_positive_float(item.get("price"))
        raw_sale = _to_positive_float(item.get("sell_price"))

        if raw_regular is None and raw_sale is None:
            logger.warning(
                "[%s] Skipping product %s with invalid prices (price=%r, sell_price=%r)",
                cls.store_id,
                external_id,
                item.get("price"),
                item.get("sell_price"),
            )
            return None

        regular_price = round(raw_regular if raw_regular is not None else raw_sale, 2)
        sale_price = round(raw_sale if raw_sale is not None else raw_regular, 2)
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
        """Parse a Krishibid /category/offers/{warehouse} response into RawProduct models."""
        if (
            not isinstance(payload, Mapping)
            or not isinstance(payload.get("productList"), Mapping)
            or not isinstance(payload["productList"].get("data"), list)
        ):
            raise ValueError(
                "Unexpected Krishibid Bazaar API payload: expected object with 'productList.data' list"
            )

        timestamp = (
            scraped_at if scraped_at is not None else datetime.now(timezone.utc)
        )
        parsed: list[RawProduct] = []
        for item in payload["productList"]["data"]:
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
        """Parse a Krishibid /search/{query} response into RawProduct models."""
        if (
            not isinstance(payload, Mapping)
            or not isinstance(payload.get("getData"), Mapping)
            or not isinstance(payload["getData"].get("data"), list)
        ):
            raise ValueError(
                "Unexpected Krishibid Bazaar search API payload: expected object with 'getData.data' list"
            )

        timestamp = (
            scraped_at if scraped_at is not None else datetime.now(timezone.utc)
        )
        parsed: list[RawProduct] = []
        for item in payload["getData"]["data"]:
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
        """Fetch page 1 of Krishibid Bazaar's public search API for ``query``."""
        encoded = quote(query.strip(), safe="")
        url = f"{self.search_base_url.rstrip('/')}/{encoded}"
        payload = self.get_json(url, params={"warehouse": self.warehouse_id})
        return self.parse_search_payload(payload, scraped_at=scraped_at)

    def scrape(self) -> list[RawProduct]:
        """Paginate Krishibid Bazaar's offers category and deduplicate products."""
        scraped_at = datetime.now(timezone.utc)
        collected: list[RawProduct] = []
        seen_ids: set[str] = set()
        offers_url = f"{self.offers_base_url.rstrip('/')}/{self.warehouse_id}"

        for page in range(1, self.max_pages + 1):
            payload = self.get_json(offers_url, params={"page": page})
            page_products = self.parse_payload(payload, scraped_at=scraped_at)
            for product in page_products:
                if product.external_id not in seen_ids:
                    seen_ids.add(product.external_id)
                    collected.append(product)

            product_list = payload["productList"]
            raw_items = product_list["data"]
            if not raw_items:
                break

            last_page = _to_positive_int(product_list.get("last_page"))
            if last_page is not None and page >= last_page:
                break

        return collected


KrishibidBazaarScraper = KrishibidBazaarAdapter
