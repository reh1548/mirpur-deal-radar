"""Store scraper adapters for Mirpur Deal Radar."""

from src.scrapers.agora import (
    AGORA_OFFER_URLS,
    AgoraAdapter,
    AgoraScraper,
)
from src.scrapers.base import AdapterResult, BaseAdapter, run_adapters
from src.scrapers.meenabazar import (
    MEENABAZAR_OFFERS_URL,
    MeenaBazarAdapter,
    MeenaBazarScraper,
)
from src.scrapers.princebazar import (
    PRINCEBAZAR_OFFER_URLS,
    PrinceBazarAdapter,
    PrinceBazarScraper,
)
from src.scrapers.shwapno import (
    SHWAPNO_DEALS_PAGE_URL,
    SHWAPNO_DEALS_URL,
    SHWAPNO_FALLBACK_CAMPAIGN_ID,
    ShwapnoAdapter,
    ShwapnoScraper,
)

__all__ = [
    "AGORA_OFFER_URLS",
    "AdapterResult",
    "AgoraAdapter",
    "AgoraScraper",
    "BaseAdapter",
    "MEENABAZAR_OFFERS_URL",
    "MeenaBazarAdapter",
    "MeenaBazarScraper",
    "PRINCEBAZAR_OFFER_URLS",
    "PrinceBazarAdapter",
    "PrinceBazarScraper",
    "SHWAPNO_DEALS_PAGE_URL",
    "SHWAPNO_DEALS_URL",
    "SHWAPNO_FALLBACK_CAMPAIGN_ID",
    "ShwapnoAdapter",
    "ShwapnoScraper",
    "run_adapters",
]
