"""Watchlist matching, conversion, and promo-feed deduplication."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from typing import Literal, Optional

from src.engine.normalizer import compute_unit_price, parse_unit
from src.engine.scorer import _contains_keyword, _normalize_text
from src.models import (
    RawProduct,
    StoreId,
    WatchlistConfig,
    WatchlistItem,
    WatchlistProduct,
)

DEFAULT_MAX_WATCHLIST_PER_STORE_ITEM = 15


def matches_watchlist_item(name: str, item: WatchlistItem) -> bool:
    """Return True if a product title matches an item's aliases and no exclusions."""
    normalized_name = _normalize_text(name)
    if not normalized_name:
        return False

    if any(
        _contains_keyword(normalized_name, excluded)
        for excluded in item.exclude_keywords
    ):
        return False

    return any(
        _contains_keyword(normalized_name, alias) for alias in item.aliases
    )


def match_watchlist_id(
    name: str,
    watchlist: WatchlistConfig | Sequence[WatchlistItem],
) -> Optional[str]:
    """Return the first matching watchlist item id in configured order, or None."""
    items = watchlist.items if isinstance(watchlist, WatchlistConfig) else watchlist
    for item in items:
        if matches_watchlist_item(name, item):
            return item.id
    return None


def raw_to_watchlist_product(
    product: RawProduct,
    watchlist_id: str,
    *,
    source: Literal["promo", "search", "both"] = "search",
) -> WatchlistProduct:
    """Convert a RawProduct into a WatchlistProduct with promo and unit pricing."""
    original_price = round(product.regular_price, 2)
    current_price = round(product.sale_price, 2)
    is_promo = current_price < original_price
    discount_amount = round(original_price - current_price, 2)
    discount_pct = (
        round((discount_amount / original_price) * 100.0, 1) if is_promo else 0.0
    )

    unit_qty, unit_type = parse_unit(product.name)
    unit_price = compute_unit_price(current_price, unit_qty)
    if unit_qty is None or unit_type is None or unit_price is None:
        unit_qty = None
        unit_type = None
        unit_price = None

    return WatchlistProduct(
        store_id=product.store_id,
        external_id=product.external_id,
        watchlist_id=watchlist_id,
        name=product.name,
        current_price=current_price,
        original_price=original_price,
        is_promo=is_promo,
        discount_amount=discount_amount,
        discount_pct=discount_pct,
        in_stock=product.in_stock,
        unit_qty=unit_qty,
        unit_type=unit_type,
        unit_price=unit_price,
        url=product.url,
        image_url=product.image_url,
        source=source,
        scraped_at=product.scraped_at,
    )


def _prefer_candidate(
    existing: WatchlistProduct, candidate: WatchlistProduct
) -> WatchlistProduct:
    """Choose the better-priced WatchlistProduct (lower current, then higher discount)."""
    existing_key = (existing.current_price, -existing.discount_amount)
    candidate_key = (candidate.current_price, -candidate.discount_amount)
    if candidate_key < existing_key:
        return candidate
    return existing


def merge_watchlist_and_promo(
    search_products: Iterable[WatchlistProduct],
    promo_products: Iterable[RawProduct],
    watchlist: WatchlistConfig,
    *,
    max_per_store_item: int = DEFAULT_MAX_WATCHLIST_PER_STORE_ITEM,
) -> list[WatchlistProduct]:
    """Deduplicate search watchlist SKUs against each store's promo feed.

    - Drops out-of-stock products.
    - When the same ``(store_id, external_id)`` exists in both feeds, keeps the
      better price and marks ``source="both"``.
    - Adds unmatched in-stock promo items that match a watchlist staple with
      ``source="promo"``.
    - Caps results per ``(store_id, watchlist_id)`` to ``max_per_store_item``
      while prioritizing promo items first.
    """
    if max_per_store_item < 1:
        raise ValueError("max_per_store_item must be >= 1")

    by_key: dict[tuple[StoreId, str], WatchlistProduct] = {}
    search_keys: set[tuple[StoreId, str]] = set()

    for wp in search_products:
        if not wp.in_stock:
            continue
        key = (wp.store_id, wp.external_id)
        search_keys.add(key)
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = wp
        else:
            by_key[key] = _prefer_candidate(existing, wp)

    for raw in promo_products:
        if not raw.in_stock:
            continue
        key = (raw.store_id, raw.external_id)
        existing = by_key.get(key)
        if existing is not None:
            promo_wp = raw_to_watchlist_product(
                raw, existing.watchlist_id, source="promo"
            )
            winner = _prefer_candidate(existing, promo_wp)
            merged_source: Literal["promo", "search", "both"] = (
                "both" if key in search_keys else winner.source
            )
            by_key[key] = winner.model_copy(update={"source": merged_source})
            continue

        wid = match_watchlist_id(raw.name, watchlist)
        if wid is not None:
            by_key[key] = raw_to_watchlist_product(raw, wid, source="promo")

    grouped: dict[tuple[StoreId, str], list[WatchlistProduct]] = defaultdict(list)
    for wp in by_key.values():
        grouped[(wp.store_id, wp.watchlist_id)].append(wp)

    capped: list[WatchlistProduct] = []
    for items in grouped.values():
        items.sort(
            key=lambda p: (
                not p.is_promo,
                p.unit_price if p.unit_price is not None else math.inf,
                p.current_price,
                p.name,
            )
        )
        capped.extend(items[:max_per_store_item])

    capped.sort(
        key=lambda p: (
            p.watchlist_id,
            p.store_id,
            not p.is_promo,
            p.unit_price if p.unit_price is not None else math.inf,
            p.current_price,
            p.name,
        )
    )
    return capped
