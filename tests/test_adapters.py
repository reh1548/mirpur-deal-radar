"""Offline unit and fixture tests for src/scrapers/base.py and shwapno.py."""

from __future__ import annotations

import copy
import json
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, ClassVar

import httpx
import pytest

from src.engine.normalizer import normalize_products
from src.engine.scorer import score_deals
from src.models import (
    DealsPayload,
    RawProduct,
    StoreId,
    load_staples_config,
    load_stores_config,
)
from src.scrapers import (
    AGORA_OFFER_URLS,
    AdapterResult,
    AgoraAdapter,
    AgoraScraper,
    BaseAdapter,
    KRISHIBID_OFFERS_BASE_URL,
    KrishibidBazaarAdapter,
    KrishibidBazaarScraper,
    MEENABAZAR_OFFERS_URL,
    MeenaBazarAdapter,
    MeenaBazarScraper,
    PRINCEBAZAR_OFFER_URLS,
    PrinceBazarAdapter,
    PrinceBazarScraper,
    SHWAPNO_DEALS_PAGE_URL,
    SHWAPNO_DEALS_URL,
    SHWAPNO_FALLBACK_CAMPAIGN_ID,
    ShwapnoAdapter,
    ShwapnoScraper,
    UNIMART_DISCOUNTED_URL,
    UnimartAdapter,
    UnimartScraper,
    run_adapters,
)
from src.scrapers.base import (
    DEFAULT_MAX_DELAY_SECONDS,
    DEFAULT_MIN_DELAY_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
    DEFAULT_USER_AGENT,
)

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "shwapno_sample.json"
DEALS_PAGE_FIXTURE_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "shwapno_deals_page.html"
)
AGORA_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "agora_sample.html"
MEENABAZAR_FIXTURE_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "meenabazar_sample.json"
)
PRINCEBAZAR_FIXTURE_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "princebazar_sample.json"
)
UNIMART_FIXTURE_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "unimart_sample.json"
)
KRISHIBID_FIXTURE_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "krishibidbazaar_sample.json"
)
FIXED_TS = datetime(2026, 12, 19, 2, 0, tzinfo=timezone.utc)


class FakeClock:
    """Deterministic monotonic clock and sleep recorder (zero real waiting)."""

    def __init__(self, start: float = 100.0) -> None:
        self.now = start
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class DummyAdapter(BaseAdapter):
    """Minimal concrete BaseAdapter for testing base behavior."""

    store_id: ClassVar[StoreId] = "princebazar"

    def __init__(self, scrape_fn: Any = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._scrape_fn = scrape_fn

    def scrape(self) -> list[RawProduct]:
        if self._scrape_fn is not None:
            return self._scrape_fn()
        return []


class FailingAdapter(BaseAdapter):
    """Adapter that always raises to verify fail isolation."""

    store_id: ClassVar[StoreId] = "agora"

    def __init__(self, exc: Exception, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._exc = exc

    def scrape(self) -> list[RawProduct]:
        raise self._exc


@pytest.fixture(scope="module")
def shwapno_fixture() -> dict[str, Any]:
    with FIXTURE_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture(scope="module")
def shwapno_deals_page_html() -> str:
    return DEALS_PAGE_FIXTURE_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def agora_fixture_html() -> str:
    return AGORA_FIXTURE_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def meenabazar_fixture() -> dict[str, Any]:
    with MEENABAZAR_FIXTURE_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture(scope="module")
def princebazar_fixture() -> dict[str, Any]:
    with PRINCEBAZAR_FIXTURE_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture(scope="module")
def unimart_fixture() -> dict[str, Any]:
    with UNIMART_FIXTURE_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture(scope="module")
def krishibid_fixture() -> dict[str, Any]:
    with KRISHIBID_FIXTURE_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _single_campaign_html(campaign_id: str = SHWAPNO_FALLBACK_CAMPAIGN_ID) -> str:
    return (
        f'<script>self.__next_f.push([1,"[\\"$\\",\\"div\\",\\"{campaign_id}\\",'
        '{\\"className\\":\\"w-full sm:w-1/2 md:w-1/3 mb-4 brand-item px-2\\"}]"])</script>'
    )


def _sample_raw_product(
    store_id: StoreId = "princebazar", external_id: str = "ext-1"
) -> RawProduct:
    return RawProduct(
        store_id=store_id,
        external_id=external_id,
        name="Miniket Rice 5 kg",
        regular_price=400.0,
        sale_price=360.0,
        in_stock=True,
        url="https://example.com/item",
        image_url=None,
        scraped_at=FIXED_TS,
    )


# ---------------------------------------------------------------------------
# BaseAdapter configuration & lifecycle
# ---------------------------------------------------------------------------


def test_base_adapter_default_client_config_and_context_manager() -> None:
    adapter = DummyAdapter()
    assert adapter._owns_client is True
    assert adapter._client.timeout.read == DEFAULT_TIMEOUT_SECONDS
    assert adapter._client.headers["user-agent"] == DEFAULT_USER_AGENT
    assert "Mozilla/5.0" in DEFAULT_USER_AGENT

    with adapter as ctx:
        assert ctx is adapter
        assert ctx._client.is_closed is False
    assert adapter._client.is_closed is True


def test_base_adapter_does_not_close_injected_client() -> None:
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"ok": True}))
    client = httpx.Client(transport=transport)
    with DummyAdapter(client=client) as adapter:
        assert adapter._owns_client is False
        assert adapter.get_json("https://example.com/test") == {"ok": True}
    assert client.is_closed is False
    client.close()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"timeout": 0},
        {"timeout": -1},
        {"min_delay": -0.1},
        {"min_delay": 2.5, "max_delay": 1.5},
        {"max_retries": -1},
        {"backoff_base": -1.0},
    ],
)
def test_base_adapter_validates_init_parameters(kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        DummyAdapter(**kwargs)


# ---------------------------------------------------------------------------
# Polite rate limiting
# ---------------------------------------------------------------------------


def test_rate_limiting_same_domain_and_cross_domain() -> None:
    clock = FakeClock()
    seen_headers: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers["user-agent"])
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client:
        adapter = DummyAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
            rng=random.Random(42),
        )
        # First request to domain A -> no sleep
        adapter.get_json("https://store-a.example/page1")
        assert clock.sleeps == []

        # Second request to domain A immediately -> sleeps in [1.5, 2.5]
        adapter.get_json("https://store-a.example/page2")
        assert len(clock.sleeps) == 1
        assert DEFAULT_MIN_DELAY_SECONDS <= clock.sleeps[0] <= DEFAULT_MAX_DELAY_SECONDS

        # Request to domain B -> independent domain, no extra sleep
        adapter.get_json("https://store-b.example/page1")
        assert len(clock.sleeps) == 1

        # Advance clock well past cooldown on domain A -> no sleep
        clock.now += 5.0
        adapter.get_json("https://store-a.example/page3")
        assert len(clock.sleeps) == 1

        # Partial elapsed time on domain A -> sleeps only the remainder
        clock.now += 0.5
        adapter.get_json("https://store-a.example/page4")
        assert len(clock.sleeps) == 2
        assert (
            DEFAULT_MIN_DELAY_SECONDS - 0.5
            <= clock.sleeps[1]
            <= DEFAULT_MAX_DELAY_SECONDS - 0.5
        )

    assert all(ua == DEFAULT_USER_AGENT for ua in seen_headers)


# ---------------------------------------------------------------------------
# Retries & exponential backoff
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("status_code", [500, 503])
def test_retries_on_5xx_with_exponential_backoff_then_recovers(
    status_code: int,
) -> None:
    clock = FakeClock()
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(status_code, text="temporary error")
        return httpx.Response(200, json={"recovered": True})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = DummyAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        data = adapter.get_json("https://example.com/deals")

    assert data == {"recovered": True}
    assert attempts == 3
    assert clock.sleeps == [1.5, 3.0]


def test_raises_after_exhausting_5xx_retries() -> None:
    clock = FakeClock()
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(502, text="bad gateway")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = DummyAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        with pytest.raises(httpx.HTTPStatusError):
            adapter.get_json("https://example.com/deals")

    assert attempts == 3
    assert clock.sleeps == [1.5, 3.0]


def test_retries_on_timeout_then_recovers_and_exhausts() -> None:
    clock = FakeClock()
    attempts = 0

    def recover_handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ReadTimeout("timed out", request=request)
        return httpx.Response(200, json={"ok": True})

    with httpx.Client(transport=httpx.MockTransport(recover_handler)) as client:
        adapter = DummyAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        assert adapter.get_json("https://example.com/deals") == {"ok": True}
    assert attempts == 2
    assert clock.sleeps == [1.5]

    clock2 = FakeClock()
    attempts2 = 0

    def always_timeout(request: httpx.Request) -> httpx.Response:
        nonlocal attempts2
        attempts2 += 1
        raise httpx.ReadTimeout("timed out", request=request)

    with httpx.Client(transport=httpx.MockTransport(always_timeout)) as client:
        adapter = DummyAdapter(
            client=client,
            sleep_fn=clock2.sleep,
            monotonic_fn=clock2.monotonic,
        )
        with pytest.raises(httpx.ReadTimeout):
            adapter.get_json("https://example.com/deals")
    assert attempts2 == 3
    assert clock2.sleeps == [1.5, 3.0]


@pytest.mark.parametrize("status_code", [403, 404])
def test_never_retries_on_403_or_404(status_code: int) -> None:
    clock = FakeClock()
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(status_code, text="client error")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = DummyAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        with pytest.raises(httpx.HTTPStatusError) as exc_info:
            adapter.get_json("https://example.com/deals")

    assert exc_info.value.response.status_code == status_code
    assert attempts == 1
    assert clock.sleeps == []


# ---------------------------------------------------------------------------
# Fail isolation
# ---------------------------------------------------------------------------


def test_safe_scrape_and_run_adapters_isolate_failures() -> None:
    good_product = _sample_raw_product(store_id="princebazar", external_id="good-1")
    failing = FailingAdapter(exc=RuntimeError("schema changed"))
    healthy = DummyAdapter(scrape_fn=lambda: [good_product])

    results = run_adapters([failing, healthy])
    assert len(results) == 2

    failed_res, ok_res = results
    assert isinstance(failed_res, AdapterResult)
    assert failed_res.store_id == "agora"
    assert failed_res.status == "failed"
    assert failed_res.products == []
    assert failed_res.error_message is not None
    assert "RuntimeError: schema changed" in failed_res.error_message

    assert ok_res.store_id == "princebazar"
    assert ok_res.status == "ok"
    assert ok_res.products == [good_product]
    assert ok_res.error_message is None


def test_safe_scrape_catches_http_and_timeout_errors() -> None:
    clock = FakeClock()

    def forbidden(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="Forbidden")

    with httpx.Client(transport=httpx.MockTransport(forbidden)) as client:
        adapter = ShwapnoAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        result = adapter.safe_scrape()

    assert result.store_id == "shwapno"
    assert result.status == "failed"
    assert result.products == []
    assert result.error_message is not None
    assert "HTTPStatusError" in result.error_message
    assert "403" in result.error_message


# ---------------------------------------------------------------------------
# Shwapno fixture parsing
# ---------------------------------------------------------------------------


def test_shwapno_parse_fixture_all_39_products(shwapno_fixture: dict[str, Any]) -> None:
    products = ShwapnoAdapter.parse_payload(shwapno_fixture, scraped_at=FIXED_TS)
    assert len(products) == 39
    assert all(isinstance(p, RawProduct) for p in products)
    assert all(p.store_id == "shwapno" for p in products)
    assert all(p.scraped_at == FIXED_TS for p in products)
    assert all(p.in_stock is True for p in products)
    assert all(p.regular_price >= p.sale_price > 0 for p in products)
    assert all("\xa0" not in p.name for p in products)

    by_id = {p.external_id: p for p in products}
    assert len(by_id) == 39

    # Representative loose staple item
    miniket = by_id["696e01f4310037bf287fcb62"]
    assert miniket.name == "Miniket Rice Premium Loose Kg"
    assert miniket.regular_price == 70.0
    assert miniket.sale_price == 66.0
    assert miniket.url == "https://www.shwapno.com/miniket-rice-loose-p-jirashail"
    assert miniket.image_url == (
        "https://d2t8nl1y0ie1km.cloudfront.net/images/thumbs/"
        "65fa94e1115075f231ec519a_Miniket-Rice-Loose-Premium_1.webp"
    )

    # NBSP normalized in product name
    br28 = by_id["696e01ed310037bf287fc461"]
    assert br28.name == "BR 28 Rice Loose Kg"

    chinigura = by_id["696e01f5310037bf287fcbe6"]
    assert chinigura.name == "Chinigura Rice Loose (P) (BRRI-34) Kg"

    # Fractional prices preserved accurately
    olive = by_id["68bfc4b0b1151f1cf4b4bbd7"]
    assert olive.regular_price == 2350.0
    assert olive.sale_price == 1997.5

    dal = by_id["65efed5e4029080802d039ac"]
    assert dal.regular_price == 185.0
    assert dal.sale_price == 177.8


def test_shwapno_parse_edge_cases() -> None:
    payload = {
        "products": [
            # Out of stock, sku fallback, smallDeviceUrl fallback, missing seName
            {
                "sku": "SKU-OOS-1",
                "name": "Test  Item\xa01kg",
                "price": {"priceValue": 100, "oldPriceValue": 0, "discountAmountValue": 0},
                "picture": {"smallDeviceUrl": {"imageUrl": "https://cdn.example/s.webp"}},
                "stock": "OutOfStock",
                "status": "Unavailable",
            },
            # Missing oldPriceValue with discountAmountValue fallback, no picture
            {
                "id": "id-disc-fallback",
                "name": "Fallback Oil 1L",
                "price": {"priceValue": 180, "discountAmountValue": 20},
                "seName": "/fallback-oil-1l",
                "stock": "",
                "status": "Available",
            },
            # InStock but status Unavailable -> treated as out of stock
            {
                "id": "id-status-unavail",
                "name": "Unavailable Item 500gm",
                "price": {"priceValue": 50, "oldPriceValue": 60},
                "stock": "InStock",
                "status": "Unavailable",
            },
            # Malformed items below must be skipped cleanly
            "not-a-dict",
            {"name": "No ID or SKU", "price": {"priceValue": 50}},
            {"id": "no-name", "name": "   ", "price": {"priceValue": 50}},
            {"id": "no-price", "name": "Missing Price"},
            {"id": "zero-price", "name": "Zero Price", "price": {"priceValue": 0}},
            {
                "id": "inverted-price",
                "name": "Bad Price",
                "price": {"priceValue": 120, "oldPriceValue": 100},
            },
        ]
    }

    products = ShwapnoAdapter.parse_payload(payload, scraped_at=FIXED_TS)
    assert [p.external_id for p in products] == [
        "SKU-OOS-1",
        "id-disc-fallback",
        "id-status-unavail",
    ]

    p0, p1, p2 = products
    assert p0.name == "Test Item 1kg"
    assert p0.regular_price == 100.0
    assert p0.sale_price == 100.0
    assert p0.in_stock is False
    assert p0.url == "https://www.shwapno.com/deals"
    assert p0.image_url == "https://cdn.example/s.webp"

    assert p1.regular_price == 200.0
    assert p1.sale_price == 180.0
    assert p1.in_stock is True
    assert p1.url == "https://www.shwapno.com/fallback-oil-1l"
    assert p1.image_url is None

    assert p2.in_stock is False


@pytest.mark.parametrize(
    "bad_payload",
    [
        [],
        {},
        {"products": "not-a-list"},
        {"items": []},
        None,
    ],
)
def test_shwapno_parse_payload_rejects_schema_change(bad_payload: Any) -> None:
    with pytest.raises(ValueError, match="Unexpected Shwapno API payload"):
        ShwapnoAdapter.parse_payload(bad_payload)


def test_shwapno_max_pages_validation() -> None:
    with pytest.raises(ValueError, match="max_pages"):
        ShwapnoAdapter(max_pages=0)


# ---------------------------------------------------------------------------
# Shwapno mocked HTTP scraping & pagination
# ---------------------------------------------------------------------------


def test_shwapno_scrape_single_page_exact_url_and_headers(
    shwapno_fixture: dict[str, Any],
) -> None:
    clock = FakeClock()
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        if str(request.url) == SHWAPNO_DEALS_PAGE_URL:
            return httpx.Response(200, text=_single_campaign_html())
        return httpx.Response(200, json=shwapno_fixture)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = ShwapnoAdapter(
            client=client,
            max_pages=1,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        products = adapter.scrape()

    assert len(products) == 39
    assert len(seen_requests) == 2
    assert str(seen_requests[0].url) == SHWAPNO_DEALS_PAGE_URL
    assert "text/html" in seen_requests[0].headers["accept"]
    assert str(seen_requests[1].url) == SHWAPNO_DEALS_URL
    assert seen_requests[1].headers["user-agent"] == DEFAULT_USER_AGENT
    assert seen_requests[1].headers["referer"] == "https://www.shwapno.com/"
    assert len(clock.sleeps) == 1
    assert DEFAULT_MIN_DELAY_SECONDS <= clock.sleeps[0] <= DEFAULT_MAX_DELAY_SECONDS


def test_shwapno_scrape_paginates_rate_limits_and_deduplicates(
    shwapno_fixture: dict[str, Any],
) -> None:
    clock = FakeClock()
    seen_urls: list[str] = []

    page1 = copy.deepcopy(shwapno_fixture)
    page1["totalPages"] = 2
    page1["hasNextPage"] = True

    duplicate_item = copy.deepcopy(shwapno_fixture["products"][0])
    new_item = {
        "id": "page2-unique-id",
        "name": "Rupchanda Soybean Oil 5 Ltr",
        "seName": "rupchanda-soybean-oil-5-ltr",
        "price": {"oldPriceValue": 900, "priceValue": 840},
        "picture": {
            "largeDeviceUrl": {"imageUrl": "https://cdn.example/oil.webp"}
        },
        "stock": "InStock",
        "status": "Available",
    }
    page2 = {
        "products": [duplicate_item, new_item],
        "pageNumber": 2,
        "totalPages": 2,
        "hasNextPage": False,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if str(request.url) == SHWAPNO_DEALS_PAGE_URL:
            return httpx.Response(200, text=_single_campaign_html())
        if request.url.params.get("pageNumber") == "2":
            return httpx.Response(200, json=page2)
        return httpx.Response(200, json=page1)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = ShwapnoAdapter(
            client=client,
            max_pages=5,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
            rng=random.Random(7),
        )
        products = adapter.scrape()

    assert len(seen_urls) == 3
    assert seen_urls[0] == SHWAPNO_DEALS_PAGE_URL
    assert seen_urls[1] == SHWAPNO_DEALS_URL
    assert "pageNumber=2" in seen_urls[2]
    assert len(clock.sleeps) == 2
    assert all(
        DEFAULT_MIN_DELAY_SECONDS <= delay <= DEFAULT_MAX_DELAY_SECONDS
        for delay in clock.sleeps
    )
    assert len(products) == 40
    assert products[-1].external_id == "page2-unique-id"


def test_shwapno_scrape_pagination_preserves_query_params() -> None:
    clock = FakeClock()
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        if str(request.url) == SHWAPNO_DEALS_PAGE_URL:
            return httpx.Response(200, text=_single_campaign_html())
        page_number = int(request.url.params.get("pageNumber", "1"))
        return httpx.Response(
            200,
            json={
                "products": [
                    {
                        "id": f"item-page-{page_number}",
                        "name": f"Miniket Rice {page_number} kg",
                        "seName": f"miniket-rice-{page_number}-kg",
                        "price": {"oldPriceValue": 100, "priceValue": 90},
                        "stock": "InStock",
                        "status": "Available",
                    }
                ],
                "pageNumber": page_number,
                "totalPages": 3,
                "hasNextPage": page_number < 3,
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = ShwapnoAdapter(
            client=client,
            max_pages=5,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        products = adapter.scrape()

    assert len(products) == 3
    assert len(seen_requests) == 4
    assert str(seen_requests[0].url) == SHWAPNO_DEALS_PAGE_URL

    p1_params = seen_requests[1].url.params
    assert p1_params.get("orderby") == "5"
    assert p1_params.get("id") == SHWAPNO_FALLBACK_CAMPAIGN_ID
    assert "pageNumber" not in p1_params

    for idx, expected_page in ((2, "2"), (3, "3")):
        params = seen_requests[idx].url.params
        assert params.get("orderby") == "5"
        assert params.get("id") == SHWAPNO_FALLBACK_CAMPAIGN_ID
        assert params.get("pageNumber") == expected_page


def test_shwapno_safe_scrape_403_never_retries() -> None:
    clock = FakeClock()
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(403, text="Blocked")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = ShwapnoAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        result = adapter.safe_scrape()

    assert result.status == "failed"
    assert result.products == []
    assert seen_urls == [SHWAPNO_DEALS_PAGE_URL, SHWAPNO_DEALS_URL]
    assert len(clock.sleeps) == 1
    assert DEFAULT_MIN_DELAY_SECONDS <= clock.sleeps[0] <= DEFAULT_MAX_DELAY_SECONDS


# ---------------------------------------------------------------------------
# Shwapno campaign auto-discovery & cross-campaign deduplication
# ---------------------------------------------------------------------------


def test_shwapno_scraper_alias_matches_adapter() -> None:
    assert ShwapnoScraper is ShwapnoAdapter


def test_shwapno_extract_campaign_ids_from_real_deals_page_fixture(
    shwapno_deals_page_html: str,
) -> None:
    ids = ShwapnoAdapter.extract_campaign_ids(shwapno_deals_page_html)
    assert ids == [
        "662a35d5d965db51765fa97d",
        "66d9913ce159d315bfa55ada",
        "6625f755c73e4d62ca771441",
        "661e41d6366a4503f1b54ee5",
        "6a61edb61b630f8cacf342e6",
        "661e3dfb366a4503f1b19391",
        "662123ad6068f8347ebab3ad",
    ]
    assert len(ids) == len(set(ids))
    # Cloudfront image ObjectIDs inside the fixture must not be treated as campaigns.
    assert "662a3e1b4e4f8663d0a95324" not in ids


def test_shwapno_extract_campaign_ids_handles_api_urls_and_deduplicates() -> None:
    html = (
        '<html><body>'
        '<a href="/api/deals/products?orderby=5&id=AAAAAAAAAAAAAAAAAAAAAAAA">A</a>'
        '<a href="/api/deals/products?id=bbbbbbbbbbbbbbbbbbbbbbbb&orderby=5">B</a>'
        '<a href="/api/deals/products?orderby=5&id=aaaaaaaaaaaaaaaaaaaaaaaa">Dup</a>'
        '</body></html>'
    )
    assert ShwapnoAdapter.extract_campaign_ids(html) == [
        "aaaaaaaaaaaaaaaaaaaaaaaa",
        "bbbbbbbbbbbbbbbbbbbbbbbb",
    ]


def test_shwapno_scrape_discovers_multiple_campaigns_and_deduplicates() -> None:
    clock = FakeClock()
    campaign_a = "111111111111111111111111"
    campaign_b = "222222222222222222222222"
    seen_urls: list[str] = []

    deals_html = _single_campaign_html(campaign_a) + _single_campaign_html(campaign_b)
    shared_item = {
        "id": "shared-prod-1",
        "name": "Miniket Rice 5 kg",
        "seName": "miniket-rice-5-kg",
        "price": {"oldPriceValue": 400, "priceValue": 360},
        "stock": "InStock",
        "status": "Available",
    }
    only_a = {
        "id": "camp-a-item",
        "name": "Soybean Oil 1 L",
        "seName": "soybean-oil-1-l",
        "price": {"oldPriceValue": 190, "priceValue": 175},
        "stock": "InStock",
        "status": "Available",
    }
    only_b = {
        "id": "camp-b-item",
        "name": "Deshi Potato 1 kg",
        "seName": "deshi-potato-1-kg",
        "price": {"oldPriceValue": 40, "priceValue": 32},
        "stock": "InStock",
        "status": "Available",
    }
    shared_item_camp_b = copy.deepcopy(shared_item)
    shared_item_camp_b["name"] = "Miniket Rice 5 kg (Campaign B Duplicate)"

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if str(request.url) == SHWAPNO_DEALS_PAGE_URL:
            return httpx.Response(200, text=deals_html)
        cid = request.url.params.get("id")
        if cid == campaign_a:
            return httpx.Response(
                200,
                json={"products": [shared_item, only_a], "hasNextPage": False},
            )
        if cid == campaign_b:
            return httpx.Response(
                200,
                json={"products": [shared_item_camp_b, only_b], "hasNextPage": False},
            )
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = ShwapnoAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        products = adapter.scrape()

    assert seen_urls[0] == SHWAPNO_DEALS_PAGE_URL
    assert f"id={campaign_a}" in seen_urls[1]
    assert f"id={campaign_b}" in seen_urls[2]
    assert len(clock.sleeps) == 2
    assert all(
        DEFAULT_MIN_DELAY_SECONDS <= delay <= DEFAULT_MAX_DELAY_SECONDS
        for delay in clock.sleeps
    )
    assert [p.external_id for p in products] == [
        "shared-prod-1",
        "camp-a-item",
        "camp-b-item",
    ]
    assert products[0].name == "Miniket Rice 5 kg"


def test_shwapno_scrape_falls_back_when_deals_page_has_no_campaigns(
    shwapno_fixture: dict[str, Any],
) -> None:
    clock = FakeClock()
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if str(request.url) == SHWAPNO_DEALS_PAGE_URL:
            return httpx.Response(200, text="<html><body>No active deals</body></html>")
        return httpx.Response(200, json=shwapno_fixture)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = ShwapnoAdapter(
            client=client,
            max_pages=1,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        products = adapter.scrape()

    assert seen_urls == [SHWAPNO_DEALS_PAGE_URL, SHWAPNO_DEALS_URL]
    assert len(products) == 39


@pytest.mark.parametrize("failure_mode", ["http_500", "timeout"])
def test_shwapno_scrape_falls_back_when_deals_page_fetch_fails(
    failure_mode: str,
    shwapno_fixture: dict[str, Any],
) -> None:
    clock = FakeClock()
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if str(request.url) == SHWAPNO_DEALS_PAGE_URL:
            if failure_mode == "http_500":
                return httpx.Response(500, text="Server Error")
            raise httpx.ReadTimeout("timed out", request=request)
        return httpx.Response(200, json=shwapno_fixture)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = ShwapnoAdapter(
            client=client,
            max_pages=1,
            max_retries=0,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        products = adapter.scrape()

    assert seen_urls == [SHWAPNO_DEALS_PAGE_URL, SHWAPNO_DEALS_URL]
    assert len(products) == 39


def test_shwapno_scrape_isolates_single_campaign_failure() -> None:
    clock = FakeClock()
    bad_campaign = "aaaaaaaaaaaaaaaaaaaaaaaa"
    good_campaign = "bbbbbbbbbbbbbbbbbbbbbbbb"

    deals_html = _single_campaign_html(bad_campaign) + _single_campaign_html(
        good_campaign
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == SHWAPNO_DEALS_PAGE_URL:
            return httpx.Response(200, text=deals_html)
        if request.url.params.get("id") == bad_campaign:
            return httpx.Response(404, text="Campaign expired")
        return httpx.Response(
            200,
            json={
                "products": [
                    {
                        "id": "good-item-1",
                        "name": "Fresh Sugar 1 kg",
                        "seName": "fresh-sugar-1-kg",
                        "price": {"oldPriceValue": 140, "priceValue": 125},
                        "stock": "InStock",
                        "status": "Available",
                    }
                ],
                "hasNextPage": False,
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = ShwapnoAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        products = adapter.scrape()

    assert [p.external_id for p in products] == ["good-item-1"]


def test_shwapno_fixture_integrates_with_normalizer_and_scorer(
    shwapno_fixture: dict[str, Any],
) -> None:
    raw_products = ShwapnoAdapter.parse_payload(shwapno_fixture, scraped_at=FIXED_TS)
    normalized = normalize_products(raw_products)
    assert len(normalized) == 39

    payload = score_deals(
        normalized,
        load_stores_config(),
        load_staples_config(),
        generated_at=FIXED_TS,
    )
    assert isinstance(payload, DealsPayload)
    assert len(payload.top_deals) > 0
    assert len(payload.staple_deals) > 0

    by_store = {s.store_id: s for s in payload.store_summaries}
    assert by_store["shwapno"].status == "ok"
    assert by_store["shwapno"].deal_count == len(payload.top_deals)
    assert by_store["shwapno"].staple_savings_total > 0


# ---------------------------------------------------------------------------
# Agora fixture parsing, edge cases, and mocked HTTP scraping
# ---------------------------------------------------------------------------


def test_agora_scraper_alias_matches_adapter() -> None:
    assert AgoraScraper is AgoraAdapter


def test_agora_parse_fixture_products(agora_fixture_html: str) -> None:
    products = AgoraAdapter.parse_html(agora_fixture_html, scraped_at=FIXED_TS)
    assert len(products) == 18
    assert all(isinstance(p, RawProduct) for p in products)
    assert all(p.store_id == "agora" for p in products)
    assert all(p.scraped_at == FIXED_TS for p in products)
    assert all(p.regular_price >= p.sale_price > 0 for p in products)

    by_id = {p.external_id: p for p in products}
    assert len(by_id) == 18

    # Staple with explicit TK OFF discount
    atta = by_id["10000280"]
    assert atta.name == "Fresh atta white 2kg pkt"
    assert atta.regular_price == 140.0
    assert atta.sale_price == 124.0
    assert atta.in_stock is True
    assert atta.url == "https://agorasuperstores.com/product-details/fresh-atta?prod_id=10000280"
    assert atta.image_url is not None and "10000280.png" in atta.image_url

    # Float-noise data-price rounded cleanly
    tayas = by_id["10012367"]
    assert tayas.sale_price == 120.0
    assert tayas.regular_price == 140.0

    # HTML entity unescaped and decimal TK OFF preserved
    hellmann = by_id["10016978"]
    assert hellmann.name == "HELLMANN'S REAL MAYONNAISE 250GM JAR"
    assert hellmann.sale_price == 382.5
    assert hellmann.regular_price == 425.0

    # Non-numeric B1G1 / B2G1 badges keep regular_price == sale_price
    assert by_id["10015655"].regular_price == by_id["10015655"].sale_price == 420.0
    assert by_id["10016796"].regular_price == by_id["10016796"].sale_price == 200.0

    # Out-of-stock cards flagged properly
    oos_ids = [p.external_id for p in products if not p.in_stock]
    assert oos_ids == ["10913", "11517"]


def test_agora_parse_edge_cases() -> None:
    html_doc = """
    <div id="productGrid">
      <!-- Percent off, query prod_id fallback, title fallback, relative href -->
      <div class="product-item">
        <div class="veg-card">
          <a href="/product-details/pct-item?prod_id=9001">
            <img src="https://cdn.example/9001.png">
            <h5 class="allProduct-title">Soybean Oil 1L</h5>
            <p class="allProduct-subtext"></p>
            <p class="allProduct-subtext">20% OFF</p>
            <p class="allProduct-price" data-price="160">৳ 160</p>
          </a>
          <button class="allProduct-add-btn add-to-cart">Add To Cart</button>
        </div>
      </div>
      <!-- Out of stock via button text without disabled attr -->
      <div class="product-item">
        <div class="veg-card">
          <a href="https://agorasuperstores.com/product-details/oos?prod_id=9002"></a>
          <h5 class="allProduct-title">Sugar 1kg</h5>
          <button class="allProduct-add-btn add-to-cart" data-prod-id="9002" data-price="130">Out of Stock</button>
        </div>
      </div>
      <!-- Malformed cards skipped cleanly -->
      <div class="product-item"><div class="veg-card"><h5 class="allProduct-title">No ID</h5></div></div>
      <div class="product-item"><div class="veg-card">
        <button class="add-to-cart" data-prod-id="9003" data-price="50">Add To Cart</button>
      </div></div>
      <div class="product-item"><div class="veg-card">
        <h5 class="allProduct-title">Bad Price</h5>
        <button class="add-to-cart" data-prod-id="9004" data-price="0">Add To Cart</button>
      </div></div>
    </div>
    """
    products = AgoraAdapter.parse_html(html_doc, scraped_at=FIXED_TS)
    assert [p.external_id for p in products] == ["9001", "9002"]

    oil, sugar = products
    assert oil.name == "Soybean Oil 1L"
    assert oil.sale_price == 160.0
    assert oil.regular_price == 200.0
    assert oil.url == "https://agorasuperstores.com/product-details/pct-item?prod_id=9001"
    assert oil.in_stock is True

    assert sugar.in_stock is False
    assert sugar.regular_price == 130.0
    assert sugar.sale_price == 130.0


@pytest.mark.parametrize(
    "bad_html",
    [
        "",
        "<html><body>No grid here</body></html>",
        '<html><body><div id="other"></div></body></html>',
    ],
)
def test_agora_parse_html_rejects_schema_change(bad_html: str) -> None:
    with pytest.raises(ValueError, match="Unexpected Agora HTML payload"):
        AgoraAdapter.parse_html(bad_html)


def test_agora_offer_urls_validation() -> None:
    with pytest.raises(ValueError, match="offer_urls"):
        AgoraAdapter(offer_urls=())


def test_agora_scrape_deduplicates_prefers_higher_discount_and_isolates_failure(
    agora_fixture_html: str,
) -> None:
    clock = FakeClock()
    route_a = "https://agorasuperstores.com/route-a"
    route_b = "https://agorasuperstores.com/route-b"
    route_c = "https://agorasuperstores.com/route-c"

    # route_b repeats prod_id 10000280 with a larger discount (30 TK OFF vs 16 TK OFF)
    route_b_html = """
    <div id="productGrid">
      <div class="product-item">
        <div class="veg-card">
          <a href="https://agorasuperstores.com/product-details/fresh-atta?prod_id=10000280">
            <h5 class="allProduct-title">Fresh Atta</h5>
            <p class="allProduct-subtext">Fresh atta white 2kg pkt</p>
            <p class="allProduct-subtext">30 TK OFF</p>
            <p class="allProduct-price" data-price="110">৳ 110</p>
          </a>
          <button class="allProduct-add-btn add-to-cart" data-prod-id="10000280" data-price="110">Add To Cart</button>
        </div>
      </div>
    </div>
    """

    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen_urls.append(url)
        if url == route_a:
            return httpx.Response(200, text=agora_fixture_html)
        if url == route_b:
            return httpx.Response(200, text=route_b_html)
        return httpx.Response(404, text="Not found")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = AgoraAdapter(
            offer_urls=(route_a, route_b, route_c),
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        products = adapter.scrape()

    assert seen_urls == [route_a, route_b, route_c]
    assert len(clock.sleeps) == 2
    assert all(
        DEFAULT_MIN_DELAY_SECONDS <= delay <= DEFAULT_MAX_DELAY_SECONDS
        for delay in clock.sleeps
    )
    assert len(products) == 18
    by_id = {p.external_id: p for p in products}
    assert by_id["10000280"].sale_price == 110.0
    assert by_id["10000280"].regular_price == 140.0


def test_agora_safe_scrape_403_never_retries() -> None:
    clock = FakeClock()
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(403, text="Forbidden")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = AgoraAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        result = adapter.safe_scrape()

    assert result.store_id == "agora"
    assert result.status == "failed"
    assert result.products == []
    assert seen_urls == list(AGORA_OFFER_URLS)
    assert result.error_message is not None and "403" in result.error_message


# ---------------------------------------------------------------------------
# Meena Bazar fixture parsing, edge cases, and mocked HTTP scraping
# ---------------------------------------------------------------------------


def test_meenabazar_scraper_alias_matches_adapter() -> None:
    assert MeenaBazarScraper is MeenaBazarAdapter


def test_meenabazar_parse_fixture_products(meenabazar_fixture: dict[str, Any]) -> None:
    products = MeenaBazarAdapter.parse_payload(meenabazar_fixture, scraped_at=FIXED_TS)
    assert len(products) == 24
    assert all(isinstance(p, RawProduct) for p in products)
    assert all(p.store_id == "meenabazar" for p in products)
    assert all(p.scraped_at == FIXED_TS for p in products)
    assert all(p.regular_price >= p.sale_price > 0 for p in products)

    by_id = {p.external_id: p for p in products}
    assert len(by_id) == 24

    juice = by_id["68970"]
    assert juice.name == "Aaram Apple Fruit Juice 1ltr"
    assert juice.regular_price == 415.0
    assert juice.sale_price == 207.5
    assert juice.in_stock is True
    assert juice.url == "https://meenabazaronline.com/product/AaramAppleFruitJuice1ltr/68970"
    assert juice.image_url is not None and juice.image_url.startswith("https://")

    rice = by_id["36487"]
    assert rice.name == "Aci Nutrilife Low Gi Rice Pack 1kg"
    assert rice.regular_price == 120.0
    assert rice.sale_price == 100.0


def test_meenabazar_parse_edge_cases() -> None:
    payload = {
        "code": 201,
        "status": "success",
        "data": [
            # UnitDiscount fallback, out of stock, ItemExternalId/ItemDescription fallback
            {
                "ItemExternalId": "EXT-1",
                "ItemDescription": "Test  Dal  1kg",
                "UnitSalesPrice": "150.00",
                "DiscountSalesPrice": None,
                "UnitDiscount": "25.00",
                "StockQuantity": "0.000",
                "ItemSlug": "",
            },
            # DisPercent fallback
            {
                "ItemId": "MB-2",
                "ItemDisplayName": "Test Oil 1L",
                "UnitSalesPrice": "200.00",
                "DiscountSalesPrice": 0,
                "UnitDiscount": 0,
                "DisPercent": "10.00",
                "StockQuantity": "5.0",
                "ItemSlug": "test-oil-1l",
            },
            # Malformed items skipped
            "not-a-dict",
            {"ItemDisplayName": "No ID", "UnitSalesPrice": "100"},
            {"ItemId": "MB-NONAME", "ItemDisplayName": "   ", "UnitSalesPrice": "100"},
            {"ItemId": "MB-ZERO", "ItemDisplayName": "Zero", "UnitSalesPrice": "0"},
            {
                "ItemId": "MB-INVERTED",
                "ItemDisplayName": "Inverted",
                "UnitSalesPrice": "100",
                "DiscountSalesPrice": "120",
            },
        ],
    }

    products = MeenaBazarAdapter.parse_payload(payload, scraped_at=FIXED_TS)
    assert [p.external_id for p in products] == ["EXT-1", "MB-2"]

    p0, p1 = products
    assert p0.name == "Test Dal 1kg"
    assert p0.regular_price == 150.0
    assert p0.sale_price == 125.0
    assert p0.in_stock is False
    assert p0.url == "https://meenabazaronline.com/offer"

    assert p1.regular_price == 200.0
    assert p1.sale_price == 180.0
    assert p1.in_stock is True
    assert p1.url == "https://meenabazaronline.com/product/test-oil-1l/MB-2"


@pytest.mark.parametrize(
    "bad_payload",
    [
        [],
        {},
        {"code": 205, "message": "message", "status": "failed", "data": None},
        {"code": 201, "status": "success", "data": "not-a-list"},
        None,
    ],
)
def test_meenabazar_parse_payload_rejects_schema_change(bad_payload: Any) -> None:
    with pytest.raises(ValueError, match="Unexpected Meena Bazar API payload"):
        MeenaBazarAdapter.parse_payload(bad_payload)


def test_meenabazar_init_validation() -> None:
    with pytest.raises(ValueError, match="page_size"):
        MeenaBazarAdapter(page_size=0)
    with pytest.raises(ValueError, match="max_pages"):
        MeenaBazarAdapter(max_pages=0)


def test_meenabazar_scrape_paginates_rate_limits_and_deduplicates() -> None:
    clock = FakeClock()
    seen_requests: list[httpx.Request] = []

    def make_item(item_id: str, total: int) -> dict[str, Any]:
        return {
            "ItemId": item_id,
            "ItemDisplayName": f"Item {item_id} 1kg",
            "ItemSlug": f"item-{item_id}",
            "UnitSalesPrice": "100.00",
            "DiscountSalesPrice": "85.00",
            "StockQuantity": "5.000",
            "TotalItem": str(total),
        }

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        start_sl = int(request.url.params["StartSl"])
        if start_sl == 1:
            return httpx.Response(
                201,
                json={"code": 201, "status": "success", "data": [make_item("1", 3), make_item("2", 3)]},
            )
        return httpx.Response(
            201,
            json={"code": 201, "status": "success", "data": [make_item("2", 3), make_item("3", 3)]},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = MeenaBazarAdapter(
            client=client,
            page_size=2,
            max_pages=5,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        products = adapter.scrape()

    assert len(seen_requests) == 2
    assert str(seen_requests[0].url).startswith(MEENABAZAR_OFFERS_URL)
    assert seen_requests[0].url.params["StartSl"] == "1"
    assert seen_requests[1].url.params["StartSl"] == "3"
    assert seen_requests[0].url.params["SubUnitId"] == "1100"
    assert len(clock.sleeps) == 1
    assert DEFAULT_MIN_DELAY_SECONDS <= clock.sleeps[0] <= DEFAULT_MAX_DELAY_SECONDS
    assert [p.external_id for p in products] == ["1", "2", "3"]


def test_meenabazar_safe_scrape_http_205_failed_payload() -> None:
    clock = FakeClock()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            205,
            json={"code": 205, "message": "message", "status": "failed", "data": None},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = MeenaBazarAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        result = adapter.safe_scrape()

    assert result.store_id == "meenabazar"
    assert result.status == "failed"
    assert result.products == []
    assert result.error_message is not None and "ValueError" in result.error_message


# ---------------------------------------------------------------------------
# Prince Bazar fixture parsing, edge cases, and mocked HTTP scraping
# ---------------------------------------------------------------------------


def test_princebazar_scraper_alias_matches_adapter() -> None:
    assert PrinceBazarScraper is PrinceBazarAdapter


def test_princebazar_parse_fixture_products(princebazar_fixture: dict[str, Any]) -> None:
    products = PrinceBazarAdapter.parse_payload(princebazar_fixture, scraped_at=FIXED_TS)
    assert len(products) == 26
    assert all(isinstance(p, RawProduct) for p in products)
    assert all(p.store_id == "princebazar" for p in products)
    assert all(p.scraped_at == FIXED_TS for p in products)
    assert all(p.regular_price >= p.sale_price > 0 for p in products)

    by_id = {p.external_id: p for p in products}
    assert len(by_id) == 26

    # Integer MaximumDiscountAmount
    savory = by_id["843"]
    assert savory.regular_price == 100.0
    assert savory.sale_price == 95.0
    assert savory.in_stock is True
    assert savory.url == "https://princebazarbd.com/product/savory-agar-agar-plastic-jar-20gm-mirpur1"
    assert savory.image_url is not None and savory.image_url.startswith(
        "https://ba.princebazarbd.com/admin/"
    )

    # Decimal string MaximumDiscountAmount
    pickle = by_id["5768"]
    assert pickle.regular_price == 180.0
    assert pickle.sale_price == 160.0

    # MaximumDiscountPercent
    paratha = by_id["3384"]
    assert paratha.regular_price == 345.0
    assert paratha.sale_price == 289.8

    # units[0].pivot.price preferred over CurrentSellingPrice
    franks = by_id["110592"]
    assert franks.regular_price == 180.0
    assert franks.sale_price == 151.2

    freshener = by_id["109866"]
    assert freshener.regular_price == 340.0
    assert freshener.sale_price == 300.0

    # Out of Stock items preserved with in_stock=False
    oos_ids = sorted(p.external_id for p in products if not p.in_stock)
    assert oos_ids == ["1059", "8344"]


def test_princebazar_parse_edge_cases() -> None:
    payload = {
        "success": True,
        "data": [
            # Both pct (20% = 40) and amount (25 * scale 2 = 50) -> capped at min(40, 50) = 40
            {
                "ItemId": 101,
                "ItemName": "Dual Discount Oil 1L",
                "CurrentSellingPrice": 200,
                "MaximumDiscountPercent": 20,
                "MaximumDiscountAmount": 25,
                "stock_status": "",
                "stock_qty": "3.00",
                "ItemImage": "https://cdn.example/oil.jpg",
                "units": [{"pivot": {"price": 200}, "discount_scale": 2}],
            },
            # Loose item with negative stock_qty but stock_status "In Stock" -> in_stock=True
            {
                "ItemId": 102,
                "ItemName": "Beef Special 1kg",
                "CurrentSellingPrice": 1140,
                "MaximumDiscountAmount": "120.0000",
                "stock_status": "In Stock",
                "stock_qty": "-50.00",
                "slug": "beef-special-1kg",
            },
            # Malformed items skipped
            "not-a-dict",
            {"ItemName": "No ID", "CurrentSellingPrice": 100},
            {"ItemId": 103, "ItemName": "   ", "CurrentSellingPrice": 100},
            {"ItemId": 104, "ItemName": "Zero Price", "CurrentSellingPrice": 0},
            {
                "ItemId": 105,
                "ItemName": "Over Discounted",
                "CurrentSellingPrice": 50,
                "MaximumDiscountAmount": 60,
            },
        ],
    }

    products = PrinceBazarAdapter.parse_payload(payload, scraped_at=FIXED_TS)
    assert [p.external_id for p in products] == ["101", "102"]

    p0, p1 = products
    assert p0.regular_price == 200.0
    assert p0.sale_price == 160.0
    assert p0.in_stock is True
    assert p0.url == "https://princebazarbd.com/discount-items"
    assert p0.image_url == "https://cdn.example/oil.jpg"

    assert p1.regular_price == 1140.0
    assert p1.sale_price == 1020.0
    assert p1.in_stock is True
    assert p1.url == "https://princebazarbd.com/product/beef-special-1kg"


@pytest.mark.parametrize(
    "bad_payload",
    [
        [],
        {},
        {"success": False, "data": []},
        {"success": True, "data": "not-a-list"},
        None,
    ],
)
def test_princebazar_parse_payload_rejects_schema_change(bad_payload: Any) -> None:
    with pytest.raises(ValueError, match="Unexpected Prince Bazar API payload"):
        PrinceBazarAdapter.parse_payload(bad_payload)


def test_princebazar_init_validation() -> None:
    with pytest.raises(ValueError, match="offer_urls"):
        PrinceBazarAdapter(offer_urls=())
    with pytest.raises(ValueError, match="branch_id"):
        PrinceBazarAdapter(branch_id=0)


def test_princebazar_scrape_deduplicates_prefers_higher_discount_and_isolates_failure() -> None:
    clock = FakeClock()
    ep_a, ep_b, ep_c = PRINCEBAZAR_OFFER_URLS
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        assert request.url.params.get("branch_id") == "1"
        base = str(request.url).split("?")[0]
        if base == ep_a:
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": [
                        {
                            "ItemId": 500,
                            "ItemName": "Aci Pure Atta 2kg",
                            "CurrentSellingPrice": 140,
                            "MaximumDiscountAmount": 10,
                            "stock_status": "In Stock",
                        }
                    ],
                },
            )
        if base == ep_b:
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": [
                        {
                            "ItemId": 500,
                            "ItemName": "Aci Pure Atta 2kg",
                            "CurrentSellingPrice": 140,
                            "MaximumDiscountAmount": 25,
                            "stock_status": "In Stock",
                        },
                        {
                            "ItemId": 501,
                            "ItemName": "Pusti Soyabean Oil 5Ltr",
                            "CurrentSellingPrice": 1015,
                            "MaximumDiscountAmount": 40,
                            "stock_status": "In Stock",
                        },
                    ],
                },
            )
        return httpx.Response(500, text="Server error")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = PrinceBazarAdapter(
            client=client,
            max_retries=0,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        products = adapter.scrape()

    assert len(seen_urls) == 3
    assert len(clock.sleeps) == 2
    assert [p.external_id for p in products] == ["500", "501"]
    assert products[0].sale_price == 115.0  # kept higher discount from ep_b


def test_princebazar_safe_scrape_403_never_retries() -> None:
    clock = FakeClock()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="Forbidden")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = PrinceBazarAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        result = adapter.safe_scrape()

    assert result.store_id == "princebazar"
    assert result.status == "failed"
    assert result.products == []
    assert result.error_message is not None and "403" in result.error_message


# ---------------------------------------------------------------------------
# Unimart Online fixture parsing, pagination & fail isolation
# ---------------------------------------------------------------------------


def test_unimart_scraper_alias_matches_adapter() -> None:
    assert UnimartScraper is UnimartAdapter


def test_unimart_parse_fixture_percent_and_amount_discounts(
    unimart_fixture: dict[str, Any],
) -> None:
    products = UnimartAdapter.parse_payload(unimart_fixture, scraped_at=FIXED_TS)
    assert len(products) == 12
    assert all(p.store_id == "unimart" for p in products)
    assert all(p.in_stock is True for p in products)
    assert all(p.scraped_at == FIXED_TS for p in products)

    by_id = {p.external_id: p for p in products}
    # Percent discount: 185 with 5% off -> 175.75
    eggs = by_id["1014"]
    assert eggs.name == "RRP Unique Antibiotic Free Eggs(12 Pc Box )"
    assert eggs.regular_price == 185.0
    assert eggs.sale_price == 175.75
    assert eggs.url == "https://www.unimart.online/item-details?id=1014&page=item"
    assert eggs.image_url is not None and eggs.image_url.startswith("https://")

    # Amount discount: 75 with 10 off -> 65.0
    drink = by_id["190"]
    assert drink.regular_price == 75.0
    assert drink.sale_price == 65.0


def test_unimart_parse_edge_cases_and_schema_rejection() -> None:
    payload = {
        "products": [
            {"id": 1, "name": "OOS Item", "price": 100, "discount": 10, "discount_type": "percent", "stock": 0, "status": 1},
            {"id": 2, "name": "Disabled Item", "price": 100, "discount": 10, "discount_type": "amount", "stock": 5, "status": 0},
            {"id": 3, "name": "Invalid Discount", "price": 100, "discount": 150, "discount_type": "amount", "stock": 5, "status": 1},
            {"id": None, "name": "Missing ID", "price": 100},
            "bad-entry",
        ]
    }
    products = UnimartAdapter.parse_payload(payload, scraped_at=FIXED_TS)
    assert [p.external_id for p in products] == ["1", "2", "3"]
    assert products[0].in_stock is False
    assert products[0].sale_price == 90.0
    assert products[1].in_stock is False
    assert products[2].sale_price == 100.0

    for bad in ([], {}, {"products": "oops"}):
        with pytest.raises(ValueError, match="Unexpected Unimart API payload"):
            UnimartAdapter.parse_payload(bad)


def test_unimart_scrape_paginates_deduplicates_and_isolates_403() -> None:
    clock = FakeClock()
    seen_offsets: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url).startswith(UNIMART_DISCOUNTED_URL)
        assert request.headers.get("zoneid") == "[1]"
        assert request.headers.get("moduleid") == "1"
        assert request.headers.get("storeid") == "1"
        offset = request.url.params.get("offset")
        seen_offsets.append(offset)
        if offset == "1":
            return httpx.Response(
                200,
                json={
                    "total_size": 3,
                    "products": [
                        {"id": 10, "name": "Item A", "price": 100, "discount": 10, "discount_type": "percent", "stock": 5, "status": 1},
                        {"id": 11, "name": "Item B", "price": 200, "discount": 20, "discount_type": "amount", "stock": 5, "status": 1},
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                "total_size": 3,
                "products": [
                    {"id": 11, "name": "Item B Dup", "price": 200, "discount": 20, "discount_type": "amount", "stock": 5, "status": 1},
                    {"id": 12, "name": "Item C", "price": 150, "discount": 15, "discount_type": "amount", "stock": 5, "status": 1},
                ],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = UnimartAdapter(
            client=client,
            deals_limit=2,
            max_pages=5,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        products = adapter.scrape()

    assert seen_offsets == ["1", "2"]
    assert len(clock.sleeps) == 1
    assert [p.external_id for p in products] == ["10", "11", "12"]

    attempts = 0

    def forbidden(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(403, text="Forbidden")

    with httpx.Client(transport=httpx.MockTransport(forbidden)) as client:
        adapter = UnimartAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        res = adapter.safe_scrape()

    assert res.status == "failed"
    assert attempts == 1
    assert res.error_message is not None and "403" in res.error_message


# ---------------------------------------------------------------------------
# Krishibid Bazaar fixture parsing, pagination & fail isolation
# ---------------------------------------------------------------------------


def test_krishibid_scraper_alias_matches_adapter() -> None:
    assert KrishibidBazaarScraper is KrishibidBazaarAdapter


def test_krishibid_parse_fixture_stock_and_pack_names(
    krishibid_fixture: dict[str, Any],
) -> None:
    products = KrishibidBazaarAdapter.parse_payload(
        krishibid_fixture, scraped_at=FIXED_TS
    )
    assert len(products) == 12
    assert all(p.store_id == "krishibidbazaar" for p in products)

    by_id = {p.external_id: p for p in products}
    # Discounted in-stock item
    surf = by_id["8703"]
    assert surf.regular_price == 445.0
    assert surf.sale_price == 345.0
    assert surf.in_stock is True
    assert surf.url == "https://krishibidbazaar.com/product/buy-surf-excel-1kg-and-400ml-liquid-combo-get-100tk-discount"
    assert surf.image_url == "https://admin.krishibidbazaar.com/storage/app/product/mCq2z1O6kc8JoGoe8i748703.png"
    assert "bundle" not in surf.name.lower()

    # Measurable qty/qty_unit appended when name lacks unit
    lux = by_id["7658"]
    assert lux.name == "Lux Body Wash Black Orchid Scent & Juniper Oil 245 ml"
    assert lux.regular_price == 200.0
    assert lux.sale_price == 150.0

    # Out of Stock MUST be False even though stock_qty == "available"
    assert by_id["7574"].in_stock is False
    assert by_id["4302"].in_stock is False
    assert by_id["8701"].in_stock is False
    assert by_id["8278"].in_stock is False


def test_krishibid_parse_edge_cases_and_schema_rejection() -> None:
    payload = {
        "productList": {
            "data": [
                {"_id": "1", "name": "Fallback Price", "price": "100", "sell_price": "0", "stock": "Stock In"},
                {"_id": "2", "name": "Inverted Price", "price": "80", "sell_price": "100", "stock": "Stock In"},
                {"_id": "3", "name": "No Prices", "price": None, "sell_price": None, "stock": "Stock In"},
                {"code": "C-4", "name": "Code ID", "price": "50", "sell_price": "40", "stock": "Stock In"},
                "not-a-dict",
            ]
        }
    }
    products = KrishibidBazaarAdapter.parse_payload(payload, scraped_at=FIXED_TS)
    assert [p.external_id for p in products] == ["1", "C-4"]
    assert products[0].regular_price == 100.0
    assert products[0].sale_price == 100.0
    assert products[1].url == "https://krishibidbazaar.com/category/offers"

    for bad in ([], {}, {"productList": []}, {"productList": {"data": "oops"}}):
        with pytest.raises(ValueError, match="Unexpected Krishibid Bazaar API payload"):
            KrishibidBazaarAdapter.parse_payload(bad)


def test_krishibid_scrape_paginates_deduplicates_and_isolates_403() -> None:
    clock = FakeClock()
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        assert str(request.url).startswith(f"{KRISHIBID_OFFERS_BASE_URL}/30")
        page = request.url.params.get("page")
        if page == "1":
            return httpx.Response(
                200,
                json={
                    "productList": {
                        "current_page": 1,
                        "last_page": 2,
                        "data": [
                            {"_id": "10", "name": "Offer A", "price": "100", "sell_price": "80", "stock": "Stock In"},
                        ],
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "productList": {
                    "current_page": 2,
                    "last_page": 2,
                    "data": [
                        {"_id": "10", "name": "Offer A Dup", "price": "100", "sell_price": "80", "stock": "Stock In"},
                        {"_id": "11", "name": "Offer B", "price": "200", "sell_price": "160", "stock": "Stock In"},
                    ],
                }
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = KrishibidBazaarAdapter(
            client=client,
            max_pages=5,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        products = adapter.scrape()

    assert len(seen_urls) == 2
    assert len(clock.sleeps) == 1
    assert [p.external_id for p in products] == ["10", "11"]

    attempts = 0

    def forbidden(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(403, text="Forbidden")

    with httpx.Client(transport=httpx.MockTransport(forbidden)) as client:
        adapter = KrishibidBazaarAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        res = adapter.safe_scrape()

    assert res.status == "failed"
    assert attempts == 1
    assert res.error_message is not None and "403" in res.error_message


# ---------------------------------------------------------------------------
# Cross-store pipeline integration (offline fixtures)
# ---------------------------------------------------------------------------


def test_all_new_fixtures_integrate_with_normalizer_and_scorer(
    agora_fixture_html: str,
    meenabazar_fixture: dict[str, Any],
    princebazar_fixture: dict[str, Any],
    unimart_fixture: dict[str, Any],
    krishibid_fixture: dict[str, Any],
) -> None:
    raw = (
        AgoraAdapter.parse_html(agora_fixture_html, scraped_at=FIXED_TS)
        + MeenaBazarAdapter.parse_payload(meenabazar_fixture, scraped_at=FIXED_TS)
        + PrinceBazarAdapter.parse_payload(princebazar_fixture, scraped_at=FIXED_TS)
        + UnimartAdapter.parse_payload(unimart_fixture, scraped_at=FIXED_TS)
        + KrishibidBazaarAdapter.parse_payload(krishibid_fixture, scraped_at=FIXED_TS)
    )
    normalized = normalize_products(raw)
    payload = score_deals(
        normalized,
        load_stores_config(),
        load_staples_config(),
        generated_at=FIXED_TS,
    )
    assert isinstance(payload, DealsPayload)
    by_store = {s.store_id: s for s in payload.store_summaries}
    for sid in ("agora", "meenabazar", "princebazar", "unimart", "krishibidbazaar"):
        assert by_store[sid].status == "ok"
        assert by_store[sid].deal_count > 0
    for sid in ("agora", "meenabazar", "princebazar"):
        assert by_store[sid].staple_savings_total > 0
