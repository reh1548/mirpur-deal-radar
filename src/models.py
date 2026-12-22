"""Pydantic v2 data contracts and configuration loaders for Mirpur Deal Radar."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

StoreId = Literal[
    "shwapno",
    "meenabazar",
    "agora",
    "princebazar",
    "unimart",
    "krishibidbazaar",
]
UnitType = Literal["kg", "l", "pc"]
WatchlistUnitType = Literal["weight", "volume", "count"]

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
DEFAULT_STORES_PATH = CONFIG_DIR / "stores.json"
DEFAULT_STAPLES_PATH = CONFIG_DIR / "staples.json"
DEFAULT_WATCHLIST_PATH = CONFIG_DIR / "watchlist.json"


def _ensure_utc(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(timezone.utc)


class DeliveryFeeTier(BaseModel):
    """Order-value tier determining a store's delivery fee in BDT."""

    min_order_bdt: float = Field(ge=0)
    max_order_bdt: Optional[float] = Field(default=None, ge=0)
    fee_bdt: float = Field(ge=0)

    @model_validator(mode="after")
    def validate_tier_bounds(self) -> DeliveryFeeTier:
        if self.max_order_bdt is not None and self.max_order_bdt < self.min_order_bdt:
            raise ValueError("max_order_bdt must be >= min_order_bdt")
        return self


class StoreConfig(BaseModel):
    """Store metadata, round-trip transport, and tiered delivery cost rules."""

    store_id: StoreId
    display_name: str = Field(min_length=1)
    location: str = Field(min_length=1)
    transport_type: Literal["delivery", "rickshaw_rt"]
    transport_cost: float = Field(ge=0)
    free_delivery_threshold: Optional[float] = Field(default=None, gt=0)
    shop_url: Optional[str] = None
    branch_pinned: bool = False
    online_only: bool = False
    rickshaw_round_trip_bdt: Optional[float] = Field(default=0.0, ge=0)
    hassle_buffer_bdt: float = Field(default=150.0, ge=0)
    supports_free_pickup: bool = False
    delivery_fee_tiers: list[DeliveryFeeTier] = Field(default_factory=list)

    def calculate_delivery_fee(self, basket_total_bdt: float) -> float:
        """Return the applicable delivery fee in BDT for a given basket total."""
        if not self.delivery_fee_tiers:
            return 0.0

        ordered = sorted(
            self.delivery_fee_tiers,
            key=lambda tier: tier.min_order_bdt,
            reverse=True,
        )
        for tier in ordered:
            if basket_total_bdt >= tier.min_order_bdt and (
                tier.max_order_bdt is None or basket_total_bdt <= tier.max_order_bdt
            ):
                return tier.fee_bdt
        return 0.0


class StoresConfig(BaseModel):
    """Schema for config/stores.json."""

    stores: list[StoreConfig]


class StapleCategory(BaseModel):
    """Keyword rules for matching an essential staple category."""

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    keywords: list[str] = Field(min_length=1)
    exclude_keywords: list[str] = Field(default_factory=list)


class StaplesConfig(BaseModel):
    """Schema for config/staples.json."""

    categories: list[StapleCategory]


class WatchlistItem(BaseModel):
    """Tracked packaged/branded staple definition for regular & promo search."""

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    search_queries: list[str] = Field(min_length=1)
    aliases: list[str] = Field(min_length=1)
    unit_type: WatchlistUnitType
    exclude_keywords: list[str] = Field(default_factory=list)


class WatchlistConfig(BaseModel):
    """Schema for config/watchlist.json."""

    items: list[WatchlistItem] = Field(min_length=1)


class WatchlistMetadata(BaseModel):
    """Compact watchlist staple metadata emitted inside docs/data/deals.json."""

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    unit_type: WatchlistUnitType


class RawProduct(BaseModel):
    """Adapter output contract for a scraped product."""

    store_id: StoreId
    external_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    regular_price: float = Field(gt=0)
    sale_price: float = Field(gt=0)
    in_stock: bool
    url: str = Field(min_length=1)
    image_url: Optional[str] = None
    scraped_at: datetime

    @field_validator("scraped_at", mode="after")
    @classmethod
    def validate_scraped_at_utc(cls, value: datetime) -> datetime:
        return _ensure_utc(value, "scraped_at")

    @model_validator(mode="after")
    def validate_sale_not_above_regular(self) -> RawProduct:
        if self.sale_price > self.regular_price:
            raise ValueError("sale_price must be <= regular_price")
        return self


class NormalizedDeal(RawProduct):
    """Engine output contract with discount metrics and normalized unit pricing."""

    discount_amount: float = Field(ge=0)
    discount_pct: float = Field(ge=0, le=100)
    unit_qty: Optional[float] = Field(default=None, gt=0)
    unit_type: Optional[UnitType] = None
    unit_price: Optional[float] = Field(default=None, gt=0)
    is_staple: bool = False

    @model_validator(mode="after")
    def validate_unit_fields_consistent(self) -> NormalizedDeal:
        unit_fields = (self.unit_qty, self.unit_type, self.unit_price)
        if any(field is not None for field in unit_fields) and any(
            field is None for field in unit_fields
        ):
            raise ValueError(
                "unit_qty, unit_type, and unit_price must be all None or all set"
            )
        return self


class WatchlistProduct(BaseModel):
    """Normalized regular- or promo-priced SKU matched to a watchlist staple."""

    store_id: StoreId
    external_id: str = Field(min_length=1)
    watchlist_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    current_price: float = Field(gt=0)
    original_price: float = Field(gt=0)
    is_promo: bool
    discount_amount: float = Field(ge=0)
    discount_pct: float = Field(ge=0, le=100)
    in_stock: bool = True
    unit_qty: Optional[float] = Field(default=None, gt=0)
    unit_type: Optional[UnitType] = None
    unit_price: Optional[float] = Field(default=None, gt=0)
    url: str = Field(min_length=1)
    image_url: Optional[str] = None
    source: Literal["promo", "search", "both"] = "search"
    scraped_at: datetime

    @field_validator("scraped_at", mode="after")
    @classmethod
    def validate_scraped_at_utc(cls, value: datetime) -> datetime:
        return _ensure_utc(value, "scraped_at")

    @model_validator(mode="after")
    def validate_prices_and_units(self) -> WatchlistProduct:
        if self.current_price > self.original_price:
            raise ValueError("current_price must be <= original_price")
        expected_promo = self.current_price < self.original_price
        if self.is_promo != expected_promo:
            raise ValueError(
                "is_promo must be True iff current_price < original_price"
            )
        unit_fields = (self.unit_qty, self.unit_type, self.unit_price)
        if any(field is not None for field in unit_fields) and any(
            field is None for field in unit_fields
        ):
            raise ValueError(
                "unit_qty, unit_type, and unit_price must be all None or all set"
            )
        return self


class StoreSummary(BaseModel):
    """Per-store status and basket break-even summary."""

    store_id: StoreId
    status: Literal["ok", "failed"]
    error_message: Optional[str] = None
    deal_count: int = Field(ge=0)
    transport_cost: float = Field(ge=0)
    staple_savings_total: float = Field(ge=0)
    net_trip_value: float
    worth_the_trip: bool
    watchlist_status: Literal["ok", "failed", "skipped"] = "skipped"
    watchlist_error: Optional[str] = None
    watchlist_sku_count: int = Field(default=0, ge=0)


class DealsPayload(BaseModel):
    """Top-level JSON payload written to docs/data/deals.json."""

    generated_at: datetime
    store_summaries: list[StoreSummary]
    top_deals: list[NormalizedDeal]
    staple_deals: list[NormalizedDeal]
    stores: list[StoreConfig] = Field(default_factory=list)
    watchlist: list[WatchlistMetadata] = Field(default_factory=list)
    watchlist_products: list[WatchlistProduct] = Field(default_factory=list)

    @field_validator("generated_at", mode="after")
    @classmethod
    def validate_generated_at_utc(cls, value: datetime) -> datetime:
        return _ensure_utc(value, "generated_at")


def load_stores_config(path: Path = DEFAULT_STORES_PATH) -> dict[StoreId, StoreConfig]:
    """Load and validate config/stores.json keyed by store_id."""
    with Path(path).open("r", encoding="utf-8") as handle:
        raw_data = json.load(handle)
    parsed = StoresConfig.model_validate(raw_data)
    return {store.store_id: store for store in parsed.stores}


def load_staples_config(path: Path = DEFAULT_STAPLES_PATH) -> StaplesConfig:
    """Load and validate config/staples.json."""
    with Path(path).open("r", encoding="utf-8") as handle:
        raw_data = json.load(handle)
    return StaplesConfig.model_validate(raw_data)


def load_watchlist_config(path: Path = DEFAULT_WATCHLIST_PATH) -> WatchlistConfig:
    """Load and validate config/watchlist.json."""
    with Path(path).open("r", encoding="utf-8") as handle:
        raw_data = json.load(handle)
    return WatchlistConfig.model_validate(raw_data)
