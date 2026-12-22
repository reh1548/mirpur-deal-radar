"""Agora Superstores SSR offer pages adapter grounded in tests/fixtures/agora_sample.html."""

from __future__ import annotations

import base64
import html
import logging
import re
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, ClassVar, Optional
from urllib.parse import parse_qs, urljoin, urlparse

import httpx
from pydantic import ValidationError

from src.models import RawProduct, StoreId
from src.scrapers.base import BaseAdapter

logger = logging.getLogger(__name__)

AGORA_BASE_URL = "https://agorasuperstores.com"
AGORA_SEARCH_URL = f"{AGORA_BASE_URL}/search"
AGORA_DEFAULT_LOCATION = "Dhaka"
AGORA_OFFER_PATHS: tuple[str, ...] = (
    "/offerlist",
    "/best-saving",
    "/special-offers",
    "/hot-deal",
    "/buy-offer",
)
AGORA_OFFER_URLS: tuple[str, ...] = tuple(
    f"{AGORA_BASE_URL}{path}" for path in AGORA_OFFER_PATHS
)

_AGORA_HEADERS: dict[str, str] = {
    "Referer": f"{AGORA_BASE_URL}/",
}
_AGORA_HTML_HEADERS: dict[str, str] = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Referer": f"{AGORA_BASE_URL}/",
}

_PRODUCT_GRID_RE = re.compile(r'id\s*=\s*["\']productGrid["\']', re.IGNORECASE)
_TK_OFF_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:tk|taka|bdt)\s*off", re.IGNORECASE)
_PCT_OFF_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*off", re.IGNORECASE)


def _normalize_whitespace(value: str) -> str:
    return " ".join(html.unescape(value).split())


def _to_positive_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _extract_prod_id_from_url(url: str) -> str:
    query = parse_qs(urlparse(url).query)
    values = query.get("prod_id")
    if values:
        return values[0].strip()
    return ""


def _parse_regular_price(sale_price: float, offer_text: str) -> float:
    cleaned = _normalize_whitespace(offer_text)
    if not cleaned:
        return sale_price

    tk_match = _TK_OFF_RE.search(cleaned)
    if tk_match:
        amount = float(tk_match.group(1))
        if amount > 0:
            return round(sale_price + amount, 2)

    pct_match = _PCT_OFF_RE.search(cleaned)
    if pct_match:
        pct = float(pct_match.group(1))
        if 0 < pct < 100:
            return round(sale_price / (1.0 - pct / 100.0), 2)

    return sale_price


def _has_class(attrs: dict[str, Optional[str]], class_name: str) -> bool:
    raw_class = attrs.get("class") or ""
    return class_name in raw_class.split()


class _AgoraProductGridParser(HTMLParser):
    """Extract structured product card dicts from Agora's #productGrid HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cards: list[dict[str, Any]] = []

        self._in_grid = False
        self._grid_depth = 0

        self._current_card: Optional[dict[str, Any]] = None
        self._card_depth = 0

        self._in_title = False
        self._title_depth = 0
        self._title_parts: list[str] = []

        self._in_subtext = False
        self._subtext_depth = 0
        self._subtext_parts: list[str] = []

        self._in_button = False
        self._button_depth = 0
        self._button_parts: list[str] = []

    def handle_starttag(
        self, tag: str, attrs_list: list[tuple[str, Optional[str]]]
    ) -> None:
        attrs = dict(attrs_list)
        tag_lower = tag.lower()

        if not self._in_grid:
            if tag_lower == "div" and (attrs.get("id") or "") == "productGrid":
                self._in_grid = True
                self._grid_depth = 1
            return

        if tag_lower == "div":
            self._grid_depth += 1

        if self._current_card is None:
            if tag_lower == "div" and _has_class(attrs, "product-item"):
                self._current_card = {
                    "href": "",
                    "image_url": "",
                    "title": "",
                    "subtexts": [],
                    "price_data": None,
                    "button_prod_id": "",
                    "button_name": "",
                    "button_price": None,
                    "button_image": "",
                    "button_disabled": False,
                    "button_text": "",
                }
                self._card_depth = 1
            return

        if tag_lower == "div":
            self._card_depth += 1

        if tag_lower == "a" and not self._current_card["href"]:
            href = (attrs.get("href") or "").strip()
            if href:
                self._current_card["href"] = href

        if tag_lower == "img" and not self._current_card["image_url"]:
            src = (attrs.get("src") or "").strip()
            if src:
                self._current_card["image_url"] = src

        if tag_lower == "h5" and _has_class(attrs, "allProduct-title"):
            self._in_title = True
            self._title_depth = 1
            self._title_parts = []
        elif self._in_title and tag_lower == "h5":
            self._title_depth += 1

        if tag_lower == "p" and _has_class(attrs, "allProduct-subtext"):
            self._in_subtext = True
            self._subtext_depth = 1
            self._subtext_parts = []
        elif self._in_subtext and tag_lower == "p":
            self._subtext_depth += 1

        if tag_lower == "p" and _has_class(attrs, "allProduct-price"):
            price_attr = attrs.get("data-price")
            if price_attr is not None:
                self._current_card["price_data"] = price_attr

        if tag_lower == "button" and (
            _has_class(attrs, "add-to-cart") or _has_class(attrs, "allProduct-add-btn")
        ):
            self._in_button = True
            self._button_depth = 1
            self._button_parts = []
            self._current_card["button_prod_id"] = (
                attrs.get("data-prod-id") or ""
            ).strip()
            self._current_card["button_name"] = (
                attrs.get("data-name") or ""
            ).strip()
            if attrs.get("data-price") is not None:
                self._current_card["button_price"] = attrs.get("data-price")
            self._current_card["button_image"] = (
                attrs.get("data-image") or ""
            ).strip()
            if "disabled" in attrs:
                self._current_card["button_disabled"] = True
        elif self._in_button and tag_lower == "button":
            self._button_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if not self._in_grid:
            return

        tag_lower = tag.lower()

        if self._current_card is not None:
            if self._in_title and tag_lower == "h5":
                self._title_depth -= 1
                if self._title_depth == 0:
                    self._in_title = False
                    self._current_card["title"] = _normalize_whitespace(
                        "".join(self._title_parts)
                    )

            if self._in_subtext and tag_lower == "p":
                self._subtext_depth -= 1
                if self._subtext_depth == 0:
                    self._in_subtext = False
                    self._current_card["subtexts"].append(
                        _normalize_whitespace("".join(self._subtext_parts))
                    )

            if self._in_button and tag_lower == "button":
                self._button_depth -= 1
                if self._button_depth == 0:
                    self._in_button = False
                    self._current_card["button_text"] = _normalize_whitespace(
                        "".join(self._button_parts)
                    )

            if tag_lower == "div":
                self._card_depth -= 1
                if self._card_depth == 0:
                    self.cards.append(self._current_card)
                    self._current_card = None

        if tag_lower == "div":
            self._grid_depth -= 1
            if self._grid_depth == 0:
                self._in_grid = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_parts.append(data)
        if self._in_subtext:
            self._subtext_parts.append(data)
        if self._in_button:
            self._button_parts.append(data)


class AgoraAdapter(BaseAdapter):
    """Scraper adapter for Agora Superstores SSR offer pages."""

    store_id: ClassVar[StoreId] = "agora"

    def __init__(
        self,
        *,
        offer_urls: Sequence[str] = AGORA_OFFER_URLS,
        search_url: str = AGORA_SEARCH_URL,
        location: str = AGORA_DEFAULT_LOCATION,
        headers: Optional[Mapping[str, str]] = None,
        **kwargs: Any,
    ) -> None:
        urls = tuple(offer_urls)
        if not urls:
            raise ValueError("offer_urls must not be empty")
        merged_headers = dict(_AGORA_HEADERS)
        if headers:
            merged_headers.update(headers)
        super().__init__(headers=merged_headers, **kwargs)
        self.offer_urls = urls
        self.search_url = search_url
        self.location = location

    @staticmethod
    def encode_search_query(query: str) -> str:
        """Base64-encode a search query matching Agora's frontend encodeSearch()."""
        normalized = " ".join(query.split())
        return base64.b64encode(normalized.encode("utf-8")).decode("ascii")

    def search_query(
        self,
        query: str,
        *,
        scraped_at: Optional[datetime] = None,
    ) -> list[RawProduct]:
        """Fetch page 1 of Agora's SSR search HTML page for ``query``."""
        response = self.request(
            "GET",
            self.search_url,
            params={
                "q": self.encode_search_query(query),
                "location": self.location,
            },
            headers=_AGORA_HTML_HEADERS,
        )
        return self.parse_html(response.text, scraped_at=scraped_at)

    @classmethod
    def _parse_card(
        cls, card: Mapping[str, Any], *, scraped_at: datetime
    ) -> Optional[RawProduct]:
        raw_href = str(card.get("href") or "").strip()
        url = (
            urljoin(AGORA_BASE_URL, raw_href)
            if raw_href
            else f"{AGORA_BASE_URL}/offerlist"
        )

        external_id = str(card.get("button_prod_id") or "").strip()
        if not external_id and raw_href:
            external_id = _extract_prod_id_from_url(url)
        if not external_id:
            logger.warning("[%s] Skipping card missing prod_id: %r", cls.store_id, card.get("title"))
            return None

        subtexts: list[str] = list(card.get("subtexts") or [])
        desc_text = subtexts[0] if subtexts else ""
        offer_text = subtexts[1] if len(subtexts) >= 2 else ""

        name = _normalize_whitespace(
            desc_text
            or str(card.get("title") or "")
            or str(card.get("button_name") or "")
        )
        if not name:
            logger.warning("[%s] Skipping product %s with empty name", cls.store_id, external_id)
            return None

        raw_sale = _to_positive_float(card.get("price_data"))
        if raw_sale is None:
            raw_sale = _to_positive_float(card.get("button_price"))
        if raw_sale is None:
            logger.warning("[%s] Skipping product %s with invalid price", cls.store_id, external_id)
            return None

        sale_price = round(raw_sale, 2)
        regular_price = _parse_regular_price(sale_price, offer_text)
        if regular_price < sale_price:
            regular_price = sale_price

        button_text = str(card.get("button_text") or "").casefold()
        in_stock = not bool(card.get("button_disabled")) and "out of stock" not in button_text

        image_raw = str(card.get("image_url") or card.get("button_image") or "").strip()
        image_url = image_raw if image_raw else None

        try:
            return RawProduct(
                store_id=cls.store_id,
                external_id=external_id,
                name=name,
                regular_price=regular_price,
                sale_price=sale_price,
                in_stock=in_stock,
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
    def parse_html(
        cls,
        html_text: str,
        *,
        scraped_at: Optional[datetime] = None,
    ) -> list[RawProduct]:
        """Parse an Agora offer page HTML document into validated RawProduct models."""
        if not isinstance(html_text, str) or not _PRODUCT_GRID_RE.search(html_text):
            raise ValueError(
                "Unexpected Agora HTML payload: missing productGrid container"
            )

        parser = _AgoraProductGridParser()
        parser.feed(html_text)
        parser.close()

        timestamp = (
            scraped_at if scraped_at is not None else datetime.now(timezone.utc)
        )
        parsed: list[RawProduct] = []
        for card in parser.cards:
            product = cls._parse_card(card, scraped_at=timestamp)
            if product is not None:
                parsed.append(product)
        return parsed

    def scrape(self) -> list[RawProduct]:
        """Fetch all configured Agora offer pages and deduplicate products."""
        scraped_at = datetime.now(timezone.utc)
        collected: list[RawProduct] = []
        index_by_id: dict[str, int] = {}
        succeeded_routes = 0
        last_error: Optional[Exception] = None

        for url in self.offer_urls:
            try:
                response = self.request("GET", url, headers=_AGORA_HTML_HEADERS)
                route_products = self.parse_html(response.text, scraped_at=scraped_at)
                for product in route_products:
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
                succeeded_routes += 1
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                logger.warning(
                    "[%s] Offer route %s failed (%s: %s); continuing",
                    self.store_id,
                    url,
                    type(exc).__name__,
                    exc,
                )

        if succeeded_routes == 0 and last_error is not None:
            raise last_error

        return collected


AgoraScraper = AgoraAdapter
