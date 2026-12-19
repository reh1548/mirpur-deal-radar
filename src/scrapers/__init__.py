"""Store scraper adapters for Mirpur Deal Radar."""

from src.scrapers.base import AdapterResult, BaseAdapter, run_adapters
from src.scrapers.shwapno import (
    SHWAPNO_DEALS_PAGE_URL,
    SHWAPNO_DEALS_URL,
    SHWAPNO_FALLBACK_CAMPAIGN_ID,
    ShwapnoAdapter,
    ShwapnoScraper,
)

__all__ = [
    "AdapterResult",
    "BaseAdapter",
    "SHWAPNO_DEALS_PAGE_URL",
    "SHWAPNO_DEALS_URL",
    "SHWAPNO_FALLBACK_CAMPAIGN_ID",
    "ShwapnoAdapter",
    "ShwapnoScraper",
    "run_adapters",
]
