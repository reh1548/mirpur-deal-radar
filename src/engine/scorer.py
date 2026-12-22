"""Filtering, staple tagging, ranking, and store break-even scoring."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timezone
from typing import Literal, Optional

from src.models import (
    DealsPayload,
    NormalizedDeal,
    StaplesConfig,
    StoreConfig,
    StoreId,
    StoreSummary,
    WatchlistConfig,
    WatchlistMetadata,
    WatchlistProduct,
)

MIN_DISCOUNT_PCT = 5.0
MIN_DISCOUNT_AMOUNT = 15.0
DEFAULT_TOP_DEALS_LIMIT = 100


def _normalize_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).strip().casefold()


def _contains_keyword(normalized_name: str, keyword: str) -> bool:
    kw = _normalize_text(keyword)
    if not kw:
        return False
    if kw.isascii():
        pattern = rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])"
        return re.search(pattern, normalized_name) is not None
    return kw in normalized_name


def match_staple_category(name: str, staples_config: StaplesConfig) -> Optional[str]:
    """Return the matched staple category id for a product name, or None."""
    normalized_name = _normalize_text(name)
    if not normalized_name:
        return None

    for category in staples_config.categories:
        if any(
            _contains_keyword(normalized_name, excluded)
            for excluded in category.exclude_keywords
        ):
            continue
        if any(
            _contains_keyword(normalized_name, keyword)
            for keyword in category.keywords
        ):
            return category.id
    return None


def is_staple_product(name: str, staples_config: StaplesConfig) -> bool:
    """Return True if a product name matches any configured staple category."""
    return match_staple_category(name, staples_config) is not None


def tag_staples(
    deals: Iterable[NormalizedDeal], staples_config: StaplesConfig
) -> list[NormalizedDeal]:
    """Return copies of deals with is_staple populated from staples_config."""
    return [
        deal.model_copy(
            update={"is_staple": is_staple_product(deal.name, staples_config)}
        )
        for deal in deals
    ]


def filter_deals(deals: Iterable[NormalizedDeal]) -> list[NormalizedDeal]:
    """Drop out-of-stock items and trivial discounts (<5% AND <15 BDT)."""
    kept: list[NormalizedDeal] = []
    for deal in deals:
        if not deal.in_stock:
            continue
        if (
            deal.discount_pct < MIN_DISCOUNT_PCT
            and deal.discount_amount < MIN_DISCOUNT_AMOUNT
        ):
            continue
        kept.append(deal)
    return kept


def rank_deals(
    deals: Iterable[NormalizedDeal], *, limit: Optional[int] = None
) -> list[NormalizedDeal]:
    """Sort deals by discount_pct desc, tie-breaking by discount_amount desc."""
    ranked = sorted(
        deals,
        key=lambda d: (-d.discount_pct, -d.discount_amount, d.sale_price, d.name),
    )
    if limit is not None:
        return ranked[:limit]
    return ranked


def summarize_store(
    store_config: StoreConfig,
    deals: Iterable[NormalizedDeal],
    *,
    status: Literal["ok", "failed"] = "ok",
    error_message: Optional[str] = None,
    watchlist_status: Literal["ok", "failed", "skipped"] = "skipped",
    watchlist_error: Optional[str] = None,
    watchlist_sku_count: int = 0,
) -> StoreSummary:
    """Compute break-even trip summary for a single store."""
    transport_cost = store_config.transport_cost
    if status == "failed":
        return StoreSummary(
            store_id=store_config.store_id,
            status="failed",
            error_message=error_message,
            deal_count=0,
            transport_cost=transport_cost,
            staple_savings_total=0.0,
            net_trip_value=round(-transport_cost, 2),
            worth_the_trip=False,
            watchlist_status=watchlist_status,
            watchlist_error=watchlist_error,
            watchlist_sku_count=watchlist_sku_count,
        )

    store_deals = [
        deal
        for deal in deals
        if deal.store_id == store_config.store_id and deal.in_stock
    ]
    staple_savings_total = round(
        sum(deal.discount_amount for deal in store_deals if deal.is_staple), 2
    )
    net_trip_value = round(staple_savings_total - transport_cost, 2)

    return StoreSummary(
        store_id=store_config.store_id,
        status="ok",
        error_message=error_message,
        deal_count=len(store_deals),
        transport_cost=transport_cost,
        staple_savings_total=staple_savings_total,
        net_trip_value=net_trip_value,
        worth_the_trip=net_trip_value > 0,
        watchlist_status=watchlist_status,
        watchlist_error=watchlist_error,
        watchlist_sku_count=watchlist_sku_count,
    )


def score_deals(
    deals: Iterable[NormalizedDeal],
    stores_config: Mapping[StoreId, StoreConfig],
    staples_config: StaplesConfig,
    *,
    store_errors: Optional[Mapping[StoreId, str]] = None,
    generated_at: Optional[datetime] = None,
    top_limit: int = DEFAULT_TOP_DEALS_LIMIT,
    watchlist_config: Optional[WatchlistConfig] = None,
    watchlist_products: Optional[Sequence[WatchlistProduct]] = None,
    watchlist_statuses: Optional[Mapping[StoreId, Literal["ok", "failed", "skipped"]]] = None,
    watchlist_errors: Optional[Mapping[StoreId, str]] = None,
) -> DealsPayload:
    """Tag staples, filter trivial/OOS items, rank tabs, and summarize each store."""
    tagged = tag_staples(deals, staples_config)
    filtered = filter_deals(tagged)

    top_deals = rank_deals(filtered, limit=top_limit)
    staple_deals = rank_deals([deal for deal in filtered if deal.is_staple])

    wl_products = list(watchlist_products or [])
    wl_counts: dict[StoreId, int] = {}
    for wp in wl_products:
        wl_counts[wp.store_id] = wl_counts.get(wp.store_id, 0) + 1

    wl_statuses = watchlist_statuses or {}
    wl_errors = watchlist_errors or {}

    errors = store_errors or {}
    store_summaries = [
        summarize_store(
            store_config,
            filtered,
            status="failed" if store_id in errors else "ok",
            error_message=errors.get(store_id),
            watchlist_status=wl_statuses.get(store_id, "skipped"),
            watchlist_error=wl_errors.get(store_id),
            watchlist_sku_count=wl_counts.get(store_id, 0),
        )
        for store_id, store_config in stores_config.items()
    ]

    watchlist_metadata = (
        [
            WatchlistMetadata(id=item.id, name=item.name, unit_type=item.unit_type)
            for item in watchlist_config.items
        ]
        if watchlist_config is not None
        else []
    )

    timestamp = generated_at if generated_at is not None else datetime.now(timezone.utc)
    return DealsPayload(
        generated_at=timestamp,
        store_summaries=store_summaries,
        top_deals=top_deals,
        staple_deals=staple_deals,
        stores=list(stores_config.values()),
        watchlist=watchlist_metadata,
        watchlist_products=wl_products,
    )
