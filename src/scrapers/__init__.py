"""Store scraper adapters for Mirpur Deal Radar."""

from src.scrapers.agora import (
    AGORA_OFFER_URLS,
    AGORA_SEARCH_URL,
    AgoraAdapter,
    AgoraScraper,
)
from src.scrapers.base import (
    AdapterResult,
    BaseAdapter,
    WatchlistAdapterResult,
    run_adapters,
)
from src.scrapers.krishibidbazaar import (
    KRISHIBID_OFFERS_BASE_URL,
    KRISHIBID_SEARCH_BASE_URL,
    KrishibidBazaarAdapter,
    KrishibidBazaarScraper,
)
from src.scrapers.meenabazar import (
    MEENABAZAR_OFFERS_URL,
    MEENABAZAR_SEARCH_URL,
    MeenaBazarAdapter,
    MeenaBazarScraper,
)
from src.scrapers.princebazar import (
    PRINCEBAZAR_OFFER_URLS,
    PRINCEBAZAR_SEARCH_BASE_URL,
    PrinceBazarAdapter,
    PrinceBazarScraper,
)
from src.scrapers.shwapno import (
    SHWAPNO_DEALS_PAGE_URL,
    SHWAPNO_DEALS_URL,
    SHWAPNO_FALLBACK_CAMPAIGN_ID,
    SHWAPNO_SEARCH_API_URL,
    ShwapnoAdapter,
    ShwapnoScraper,
)
from src.scrapers.unimart import (
    UNIMART_DISCOUNTED_URL,
    UNIMART_SEARCH_URL,
    UnimartAdapter,
    UnimartScraper,
)

__all__ = [
    "AGORA_OFFER_URLS",
    "AGORA_SEARCH_URL",
    "AdapterResult",
    "AgoraAdapter",
    "AgoraScraper",
    "BaseAdapter",
    "KRISHIBID_OFFERS_BASE_URL",
    "KRISHIBID_SEARCH_BASE_URL",
    "KrishibidBazaarAdapter",
    "KrishibidBazaarScraper",
    "MEENABAZAR_OFFERS_URL",
    "MEENABAZAR_SEARCH_URL",
    "MeenaBazarAdapter",
    "MeenaBazarScraper",
    "PRINCEBAZAR_OFFER_URLS",
    "PRINCEBAZAR_SEARCH_BASE_URL",
    "PrinceBazarAdapter",
    "PrinceBazarScraper",
    "SHWAPNO_DEALS_PAGE_URL",
    "SHWAPNO_DEALS_URL",
    "SHWAPNO_FALLBACK_CAMPAIGN_ID",
    "SHWAPNO_SEARCH_API_URL",
    "ShwapnoAdapter",
    "ShwapnoScraper",
    "UNIMART_DISCOUNTED_URL",
    "UNIMART_SEARCH_URL",
    "UnimartAdapter",
    "UnimartScraper",
    "WatchlistAdapterResult",
    "run_adapters",
]
