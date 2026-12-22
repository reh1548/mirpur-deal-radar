"""Meena Bazar offers API adapter grounded in tests/fixtures/meenabazar_sample.json."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, ClassVar, Optional

from pydantic import ValidationError

from src.models import RawProduct, StoreId
from src.scrapers.base import BaseAdapter

logger = logging.getLogger(__name__)

MEENABAZAR_BASE_URL = "https://meenabazaronline.com"
MEENABAZAR_API_BASE_URL = "https://mbonlineapi.com/api/front"
MEENABAZAR_OFFERS_URL = f"{MEENABAZAR_API_BASE_URL}/offer/product/all"
MEENABAZAR_SEARCH_URL = f"{MEENABAZAR_API_BASE_URL}/search/product"
MEENABAZAR_DEFAULT_SUB_UNIT_ID = 1100  # Mirpur-12 / Pallabi outlet
MEENABAZAR_DEFAULT_AREA_ID = 0
MEENABAZAR_DEFAULT_THUMB_SIZE = "md"
DEFAULT_PAGE_SIZE = 200
DEFAULT_SEARCH_PAGE_SIZE = 50
DEFAULT_MAX_PAGES = 10

_MEENABAZAR_HEADERS: dict[str, str] = {
    "Referer": f"{MEENABAZAR_BASE_URL}/",
    "Origin": MEENABAZAR_BASE_URL,
}


def _to_positive_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _to_positive_int(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = int(float(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _extract_in_stock(item: Mapping[str, Any]) -> bool:
    raw_qty = item.get("StockQuantity")
    if raw_qty is None or isinstance(raw_qty, bool):
        return False
    try:
        return float(raw_qty) > 0.0
    except (TypeError, ValueError):
        return False


def _extract_url(item: Mapping[str, Any]) -> str:
    slug = str(item.get("ItemSlug") or "").strip().strip("/")
    item_id = str(item.get("ItemId") or "").strip()
    if slug and item_id:
        return f"{MEENABAZAR_BASE_URL}/product/{slug}/{item_id}"
    return f"{MEENABAZAR_BASE_URL}/offer"


class MeenaBazarAdapter(BaseAdapter):
    """Scraper adapter for Meena Bazar's public JSON offers endpoint."""

    store_id: ClassVar[StoreId] = "meenabazar"

    def __init__(
        self,
        *,
        offers_url: str = MEENABAZAR_OFFERS_URL,
        search_url: str = MEENABAZAR_SEARCH_URL,
        sub_unit_id: int = MEENABAZAR_DEFAULT_SUB_UNIT_ID,
        area_id: int = MEENABAZAR_DEFAULT_AREA_ID,
        thumb_size: str = MEENABAZAR_DEFAULT_THUMB_SIZE,
        page_size: int = DEFAULT_PAGE_SIZE,
        search_page_size: int = DEFAULT_SEARCH_PAGE_SIZE,
        max_pages: int = DEFAULT_MAX_PAGES,
        headers: Optional[Mapping[str, str]] = None,
        **kwargs: Any,
    ) -> None:
        if page_size < 1:
            raise ValueError("page_size must be >= 1")
        if search_page_size < 1:
            raise ValueError("search_page_size must be >= 1")
        if max_pages < 1:
            raise ValueError("max_pages must be >= 1")
        merged_headers = dict(_MEENABAZAR_HEADERS)
        if headers:
            merged_headers.update(headers)
        super().__init__(headers=merged_headers, **kwargs)
        self.offers_url = offers_url
        self.search_url = search_url
        self.sub_unit_id = sub_unit_id
        self.area_id = area_id
        self.thumb_size = thumb_size
        self.page_size = page_size
        self.search_page_size = search_page_size
        self.max_pages = max_pages

    @classmethod
    def _parse_product(
        cls, item: Any, *, scraped_at: datetime
    ) -> Optional[RawProduct]:
        if not isinstance(item, Mapping):
            logger.warning("[%s] Skipping non-object product entry: %r", cls.store_id, item)
            return None

        external_id = str(item.get("ItemId") or item.get("ItemExternalId") or "").strip()
        if not external_id:
            logger.warning(
                "[%s] Skipping product missing ItemId/ItemExternalId: %r",
                cls.store_id,
                item.get("ItemDisplayName"),
            )
            return None

        name = " ".join(
            str(item.get("ItemDisplayName") or item.get("ItemDescription") or "").split()
        )
        if not name:
            logger.warning("[%s] Skipping product %s with empty name", cls.store_id, external_id)
            return None

        raw_regular = _to_positive_float(item.get("UnitSalesPrice"))
        if raw_regular is None:
            logger.warning(
                "[%s] Skipping product %s with invalid UnitSalesPrice: %r",
                cls.store_id,
                external_id,
                item.get("UnitSalesPrice"),
            )
            return None

        raw_sale = _to_positive_float(item.get("DiscountSalesPrice"))
        if raw_sale is None:
            unit_disc = _to_positive_float(item.get("UnitDiscount"))
            dis_pct = _to_positive_float(item.get("DisPercent"))
            if unit_disc is not None and unit_disc < raw_regular:
                raw_sale = raw_regular - unit_disc
            elif dis_pct is not None and dis_pct < 100.0:
                raw_sale = raw_regular * (1.0 - dis_pct / 100.0)
            else:
                raw_sale = raw_regular

        regular_price = round(raw_regular, 2)
        sale_price = round(raw_sale, 2)
        if sale_price <= 0 or sale_price > regular_price:
            logger.warning(
                "[%s] Skipping product %s with invalid price pair (regular=%s, sale=%s)",
                cls.store_id,
                external_id,
                regular_price,
                sale_price,
            )
            return None

        raw_img = item.get("ImageUrl")
        image_url = raw_img.strip() if isinstance(raw_img, str) and raw_img.strip() else None

        try:
            return RawProduct(
                store_id=cls.store_id,
                external_id=external_id,
                name=name,
                regular_price=regular_price,
                sale_price=sale_price,
                in_stock=_extract_in_stock(item),
                url=_extract_url(item),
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
    def parse_payload(
        cls,
        payload: Any,
        *,
        scraped_at: Optional[datetime] = None,
    ) -> list[RawProduct]:
        """Parse a Meena Bazar offers API JSON response into validated RawProduct models."""
        if (
            not isinstance(payload, Mapping)
            or str(payload.get("status") or "").casefold() == "failed"
            or not isinstance(payload.get("data"), list)
        ):
            raise ValueError(
                "Unexpected Meena Bazar API payload: expected object with 'data' list"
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
        """Parse a Meena Bazar POST /search/product response into RawProduct models."""
        if (
            not isinstance(payload, Mapping)
            or str(payload.get("status") or "").casefold() == "failed"
            or not isinstance(payload.get("data"), Mapping)
            or not isinstance(payload["data"].get("product"), list)
        ):
            raise ValueError(
                "Unexpected Meena Bazar search API payload: expected object with 'data.product' list"
            )

        timestamp = (
            scraped_at if scraped_at is not None else datetime.now(timezone.utc)
        )
        parsed: list[RawProduct] = []
        for item in payload["data"]["product"]:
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
        """Fetch page 1 of Meena Bazar's public POST search API for ``query``."""
        body = {
            "TagName": query,
            "StartSl": 1,
            "NoOfItem": self.search_page_size,
            "SubUnitId": self.sub_unit_id,
            "AreaId": self.area_id,
            "ThumbSize": self.thumb_size,
            "CategoryId": [],
            "SubCategoryId": [],
            "BrandId": [],
        }
        payload = self.post_json(self.search_url, json=body)
        return self.parse_search_payload(payload, scraped_at=scraped_at)

    def scrape(self) -> list[RawProduct]:
        """Paginate Meena Bazar's offers endpoint and deduplicate products."""
        scraped_at = datetime.now(timezone.utc)
        collected: list[RawProduct] = []
        seen_ids: set[str] = set()

        for page in range(1, self.max_pages + 1):
            start_sl = (page - 1) * self.page_size + 1
            params = {
                "StartSl": start_sl,
                "NoOfItem": self.page_size,
                "SubUnitId": self.sub_unit_id,
                "AreaId": self.area_id,
                "ThumbSize": self.thumb_size,
            }
            payload = self.get_json(self.offers_url, params=params)
            page_products = self.parse_payload(payload, scraped_at=scraped_at)
            for product in page_products:
                if product.external_id not in seen_ids:
                    seen_ids.add(product.external_id)
                    collected.append(product)

            raw_items = payload["data"]
            if not raw_items or len(raw_items) < self.page_size:
                break

            total_item = (
                _to_positive_int(raw_items[0].get("TotalItem"))
                if isinstance(raw_items[0], Mapping)
                else None
            )
            if total_item is not None and (start_sl + len(raw_items) - 1) >= total_item:
                break

        return collected


MeenaBazarScraper = MeenaBazarAdapter
