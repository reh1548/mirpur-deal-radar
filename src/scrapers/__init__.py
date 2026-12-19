"""Store scraper adapters for Mirpur Deal Radar."""

from src.scrapers.base import AdapterResult, BaseAdapter, run_adapters
from src.scrapers.shwapno import SHWAPNO_DEALS_URL, ShwapnoAdapter

__all__ = [
    "AdapterResult",
    "BaseAdapter",
    "SHWAPNO_DEALS_URL",
    "ShwapnoAdapter",
    "run_adapters",
]
