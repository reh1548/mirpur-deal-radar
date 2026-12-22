"""Shwapno deals API adapter grounded in tests/fixtures/shwapno_sample.json."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, ClassVar, Optional
from collections.abc import Mapping

import httpx
from pydantic import ValidationError

from src.models import RawProduct, StoreId
from src.scrapers.base import BaseAdapter

logger = logging.getLogger(__name__)

SHWAPNO_BASE_URL = "https://www.shwapno.com"
SHWAPNO_DEALS_PAGE_URL = f"{SHWAPNO_BASE_URL}/deals"
SHWAPNO_DEALS_API_URL = f"{SHWAPNO_BASE_URL}/api/deals/products"
SHWAPNO_SEARCH_API_URL = f"{SHWAPNO_BASE_URL}/api/search"
SHWAPNO_FALLBACK_CAMPAIGN_ID = "662a35d5d965db51765fa97d"
SHWAPNO_DEALS_URL = (
    f"{SHWAPNO_DEALS_API_URL}?orderby=5&id={SHWAPNO_FALLBACK_CAMPAIGN_ID}"
)
DEFAULT_MAX_PAGES = 10

_RSC_CAMPAIGN_ID_RE = re.compile(
    r'\\?"div\\?"\s*,\s*\\?"([0-9a-f]{24})\\?"\s*,\s*\{\s*\\?"className\\?"\s*:\s*\\?"[^"]*brand-item[^"]*\\?"',
    re.IGNORECASE,
)
_API_CAMPAIGN_ID_RE = re.compile(
    r'/api/deals/products\?[^"\'\\<>\s]*?\bid=([0-9a-f]{24})\b',
    re.IGNORECASE,
)

_SHWAPNO_HEADERS: dict[str, str] = {
    "Referer": f"{SHWAPNO_BASE_URL}/",
    "Origin": SHWAPNO_BASE_URL,
}
_SHWAPNO_HTML_HEADERS: dict[str, str] = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

_IN_STOCK_VALUES = frozenset({"instock", "in stock", "available"})
_UNAVAILABLE_STATUS_VALUES = frozenset({"unavailable", "outofstock", "out of stock"})


def _to_positive_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _extract_image_url(picture: Any) -> Optional[str]:
    if not isinstance(picture, Mapping):
        return None
    for device_key in ("largeDeviceUrl", "smallDeviceUrl"):
        device = picture.get(device_key)
        if not isinstance(device, Mapping):
            continue
        for url_key in ("imageUrl", "fullSizeImageUrl"):
            candidate = device.get(url_key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    return None


def _extract_in_stock(item: Mapping[str, Any]) -> bool:
    stock_raw = str(item.get("stock") or "").strip().casefold()
    status_raw = str(item.get("status") or "").strip().casefold()
    if stock_raw:
        return (
            stock_raw in _IN_STOCK_VALUES
            and status_raw not in _UNAVAILABLE_STATUS_VALUES
        )
    return status_raw == "available"


def _extract_url(item: Mapping[str, Any]) -> str:
    se_name = item.get("seName")
    if isinstance(se_name, str) and se_name.strip():
        return f"{SHWAPNO_BASE_URL}/{se_name.strip().lstrip('/')}"
    return f"{SHWAPNO_BASE_URL}/deals"


class ShwapnoAdapter(BaseAdapter):
    """Scraper adapter for Shwapno's JSON deals endpoint."""

    store_id: ClassVar[StoreId] = "shwapno"

    def __init__(
        self,
        *,
        deals_url: str = SHWAPNO_DEALS_URL,
        deals_page_url: str = SHWAPNO_DEALS_PAGE_URL,
        search_url: str = SHWAPNO_SEARCH_API_URL,
        fallback_campaign_id: str = SHWAPNO_FALLBACK_CAMPAIGN_ID,
        max_pages: int = DEFAULT_MAX_PAGES,
        headers: Optional[Mapping[str, str]] = None,
        **kwargs: Any,
    ) -> None:
        if max_pages < 1:
            raise ValueError("max_pages must be >= 1")
        merged_headers = dict(_SHWAPNO_HEADERS)
        if headers:
            merged_headers.update(headers)
        super().__init__(headers=merged_headers, **kwargs)
        self.deals_url = deals_url
        self.deals_page_url = deals_page_url
        self.search_url = search_url
        self.fallback_campaign_id = fallback_campaign_id
        self.max_pages = max_pages

    @classmethod
    def extract_campaign_ids(cls, html: str) -> list[str]:
        """Extract unique active campaign IDs from Shwapno's /deals HTML/RSC."""
        matches = [
            match.lower()
            for pattern in (_RSC_CAMPAIGN_ID_RE, _API_CAMPAIGN_ID_RE)
            for match in pattern.findall(html)
        ]
        return list(dict.fromkeys(matches))

    def discover_campaign_ids(self) -> list[str]:
        """Fetch active campaign IDs from /deals, falling back on error or empty result."""
        try:
            response = self.request(
                "GET", self.deals_page_url, headers=_SHWAPNO_HTML_HEADERS
            )
        except httpx.HTTPError as exc:
            logger.warning(
                "[%s] Failed to fetch deals page %s (%s); falling back to %s",
                self.store_id,
                self.deals_page_url,
                type(exc).__name__,
                self.fallback_campaign_id,
            )
            return [self.fallback_campaign_id]

        campaign_ids = self.extract_campaign_ids(response.text)
        if not campaign_ids:
            logger.warning(
                "[%s] No deal campaign IDs discovered on %s; falling back to %s",
                self.store_id,
                self.deals_page_url,
                self.fallback_campaign_id,
            )
            return [self.fallback_campaign_id]

        logger.info(
            "[%s] Discovered %d active deal campaign(s): %s",
            self.store_id,
            len(campaign_ids),
            ", ".join(campaign_ids),
        )
        return campaign_ids

    def _build_campaign_page_url(self, campaign_id: str, page: int) -> str:
        params: dict[str, str] = {"id": campaign_id}
        if page > 1:
            params["pageNumber"] = str(page)
        return str(httpx.URL(self.deals_url).copy_merge_params(params))

    @classmethod
    def _parse_product(
        cls, item: Any, *, scraped_at: datetime
    ) -> Optional[RawProduct]:
        if not isinstance(item, Mapping):
            logger.warning("[%s] Skipping non-object product entry: %r", cls.store_id, item)
            return None

        external_id = str(item.get("id") or item.get("sku") or "").strip()
        if not external_id:
            logger.warning("[%s] Skipping product missing id and sku: %r", cls.store_id, item.get("name"))
            return None

        name = " ".join(str(item.get("name") or "").split())
        if not name:
            logger.warning("[%s] Skipping product %s with empty name", cls.store_id, external_id)
            return None

        price = item.get("price")
        if not isinstance(price, Mapping):
            logger.warning("[%s] Skipping product %s missing price object", cls.store_id, external_id)
            return None

        sale_price = _to_positive_float(price.get("priceValue"))
        if sale_price is None:
            logger.warning("[%s] Skipping product %s with invalid priceValue: %r", cls.store_id, external_id, price.get("priceValue"))
            return None

        old_price = _to_positive_float(price.get("oldPriceValue"))
        if old_price is not None:
            if old_price < sale_price:
                logger.warning(
                    "[%s] Skipping product %s with oldPriceValue (%s) < priceValue (%s)",
                    cls.store_id,
                    external_id,
                    old_price,
                    sale_price,
                )
                return None
            regular_price = old_price
        else:
            discount_val = _to_positive_float(price.get("discountAmountValue"))
            regular_price = (
                round(sale_price + discount_val, 2)
                if discount_val is not None
                else sale_price
            )

        try:
            return RawProduct(
                store_id=cls.store_id,
                external_id=external_id,
                name=name,
                regular_price=regular_price,
                sale_price=sale_price,
                in_stock=_extract_in_stock(item),
                url=_extract_url(item),
                image_url=_extract_image_url(item.get("picture")),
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
        """Parse a Shwapno deals API JSON response into validated RawProduct models."""
        if not isinstance(payload, Mapping) or not isinstance(
            payload.get("products"), list
        ):
            raise ValueError(
                "Unexpected Shwapno API payload: expected object with 'products' list"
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
    def parse_search_payload(
        cls,
        payload: Any,
        *,
        scraped_at: Optional[datetime] = None,
    ) -> list[RawProduct]:
        """Parse a Shwapno /api/search JSON response into validated RawProduct models."""
        if not isinstance(payload, Mapping) or not isinstance(
            payload.get("products"), list
        ):
            raise ValueError(
                "Unexpected Shwapno search API payload: expected object with 'products' list"
            )

        timestamp = (
            scraped_at if scraped_at is not None else datetime.now(timezone.utc)
        )
        parsed: list[RawProduct] = []
        for entry in payload["products"]:
            item = (
                entry["product"]
                if isinstance(entry, Mapping) and isinstance(entry.get("product"), Mapping)
                else entry
            )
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
        """Fetch page 1 of Shwapno's public search API for ``query``."""
        payload = self.get_json(
            self.search_url,
            params={"q": query, "pageNumber": 1},
        )
        return self.parse_search_payload(payload, scraped_at=scraped_at)

    def scrape(self) -> list[RawProduct]:
        """Discover active deal campaigns, paginate each, and deduplicate products."""
        scraped_at = datetime.now(timezone.utc)
        campaign_ids = self.discover_campaign_ids()
        collected: list[RawProduct] = []
        seen_ids: set[str] = set()
        succeeded_campaigns = 0
        last_error: Optional[Exception] = None

        for campaign_id in campaign_ids:
            try:
                for page in range(1, self.max_pages + 1):
                    page_url = self._build_campaign_page_url(campaign_id, page)
                    payload = self.get_json(page_url)

                    page_products = self.parse_payload(payload, scraped_at=scraped_at)
                    for product in page_products:
                        if product.external_id not in seen_ids:
                            seen_ids.add(product.external_id)
                            collected.append(product)

                    if not payload["products"]:
                        break
                    if not payload.get("hasNextPage"):
                        break
                    total_pages = payload.get("totalPages")
                    if isinstance(total_pages, int) and page >= total_pages:
                        break
                succeeded_campaigns += 1
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                logger.warning(
                    "[%s] Campaign %s failed (%s: %s); continuing",
                    self.store_id,
                    campaign_id,
                    type(exc).__name__,
                    exc,
                )

        if succeeded_campaigns == 0 and last_error is not None:
            raise last_error

        return collected


ShwapnoScraper = ShwapnoAdapter
