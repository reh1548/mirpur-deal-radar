"""Pydantic v2 data contracts and configuration loaders for Mirpur Deal Radar."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

StoreId = Literal[
    "chaldal",
    "shwapno",
    "meenabazar",
    "agora",
    "princebazar",
    "dailyshopping",
]
UnitType = Literal["kg", "l", "pc"]

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
DEFAULT_STORES_PATH = CONFIG_DIR / "stores.json"
DEFAULT_STAPLES_PATH = CONFIG_DIR / "staples.json"


def _ensure_utc(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(timezone.utc)


class StoreConfig(BaseModel):
    """Store metadata and round-trip transport or delivery cost."""

    store_id: StoreId
    display_name: str = Field(min_length=1)
    location: str = Field(min_length=1)
    transport_type: Literal["delivery", "rickshaw_rt"]
    transport_cost: float = Field(ge=0)
    free_delivery_threshold: Optional[float] = Field(default=None, gt=0)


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


class DealsPayload(BaseModel):
    """Top-level JSON payload written to docs/data/deals.json."""

    generated_at: datetime
    store_summaries: list[StoreSummary]
    top_deals: list[NormalizedDeal]
    staple_deals: list[NormalizedDeal]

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
