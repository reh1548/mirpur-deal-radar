"""Offline tests for watchlist config, matching, merging, and search scraping."""

from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, ClassVar

import httpx
import pytest
from pydantic import ValidationError

from src.engine.watchlist import (
    match_watchlist_id,
    matches_watchlist_item,
    merge_watchlist_and_promo,
    raw_to_watchlist_product,
)
from src.models import (
    DeliveryFeeTier,
    RawProduct,
    StoreId,
    WatchlistConfig,
    WatchlistItem,
    WatchlistProduct,
    load_watchlist_config,
)
from src.scrapers import (
    AGORA_SEARCH_URL,
    KRISHIBID_SEARCH_BASE_URL,
    MEENABAZAR_SEARCH_URL,
    PRINCEBAZAR_SEARCH_BASE_URL,
    SHWAPNO_SEARCH_API_URL,
    UNIMART_SEARCH_URL,
    AgoraAdapter,
    BaseAdapter,
    KrishibidBazaarAdapter,
    MeenaBazarAdapter,
    PrinceBazarAdapter,
    ShwapnoAdapter,
    UnimartAdapter,
)
from src.scrapers.base import (
    DEFAULT_MAX_DELAY_SECONDS,
    DEFAULT_MIN_DELAY_SECONDS,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
SHWAPNO_SEARCH_FIXTURE = FIXTURES_DIR / "shwapno_search_sample.json"
MEENABAZAR_SEARCH_FIXTURE = FIXTURES_DIR / "meenabazar_search_sample.json"
PRINCEBAZAR_SEARCH_FIXTURE = FIXTURES_DIR / "princebazar_search_sample.json"
AGORA_SEARCH_FIXTURE = FIXTURES_DIR / "agora_search_sample.html"
UNIMART_DEALS_FIXTURE = FIXTURES_DIR / "unimart_sample.json"
UNIMART_SEARCH_FIXTURE = FIXTURES_DIR / "unimart_search_sample.json"
KRISHIBID_DEALS_FIXTURE = FIXTURES_DIR / "krishibidbazaar_sample.json"
KRISHIBID_SEARCH_FIXTURE = FIXTURES_DIR / "krishibidbazaar_search_sample.json"
FIXED_TS = datetime(2026, 12, 22, 17, 0, tzinfo=timezone.utc)

EXPECTED_WATCHLIST_IDS = {
    "lal_atta",
    "white_atta",
    "miniket_rice",
    "chinigura_rice",
    "suji",
    "soybean_oil",
    "mustard_oil",
    "masoor_dal",
    "eggs",
    "uht_milk",
    "powder_milk",
    "butter_ghee",
    "sugar",
    "salt",
    "tea",
    "dishwash",
    "laundry_detergent",
    "handwash",
}


class FakeClock:
    """Deterministic monotonic clock and sleep recorder (zero real waiting)."""

    def __init__(self, start: float = 50.0) -> None:
        self.now = start
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class PostDummyAdapter(BaseAdapter):
    """Concrete BaseAdapter for testing post_json and unimplemented search."""

    store_id: ClassVar[StoreId] = "meenabazar"

    def scrape(self) -> list[RawProduct]:
        return []


@pytest.fixture(scope="module")
def watchlist_config() -> WatchlistConfig:
    return load_watchlist_config()


@pytest.fixture(scope="module")
def watchlist_by_id(watchlist_config: WatchlistConfig) -> dict[str, WatchlistItem]:
    return {item.id: item for item in watchlist_config.items}


@pytest.fixture(scope="module")
def shwapno_search_payload() -> dict[str, Any]:
    return json.loads(SHWAPNO_SEARCH_FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def meenabazar_search_payload() -> dict[str, Any]:
    return json.loads(MEENABAZAR_SEARCH_FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def princebazar_search_payload() -> dict[str, Any]:
    return json.loads(PRINCEBAZAR_SEARCH_FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def agora_search_html() -> str:
    return AGORA_SEARCH_FIXTURE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def unimart_search_payload() -> dict[str, Any]:
    return json.loads(UNIMART_SEARCH_FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def krishibid_search_payload() -> dict[str, Any]:
    return json.loads(KRISHIBID_SEARCH_FIXTURE.read_text(encoding="utf-8"))


def _make_raw(
    *,
    store_id: StoreId = "shwapno",
    external_id: str = "x-1",
    name: str = "Fresh Atta 2kg",
    regular_price: float = 140.0,
    sale_price: float = 140.0,
    in_stock: bool = True,
) -> RawProduct:
    return RawProduct(
        store_id=store_id,
        external_id=external_id,
        name=name,
        regular_price=regular_price,
        sale_price=sale_price,
        in_stock=in_stock,
        url=f"https://example.com/{external_id}",
        image_url=None,
        scraped_at=FIXED_TS,
    )


# ---------------------------------------------------------------------------
# Fixtures & config validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fixture_path",
    [
        SHWAPNO_SEARCH_FIXTURE,
        MEENABAZAR_SEARCH_FIXTURE,
        PRINCEBAZAR_SEARCH_FIXTURE,
        AGORA_SEARCH_FIXTURE,
        UNIMART_DEALS_FIXTURE,
        UNIMART_SEARCH_FIXTURE,
        KRISHIBID_DEALS_FIXTURE,
        KRISHIBID_SEARCH_FIXTURE,
    ],
)
def test_search_fixtures_are_under_50kb(fixture_path: Path) -> None:
    assert fixture_path.is_file()
    assert fixture_path.stat().st_size < 50 * 1024


def test_watchlist_config_has_18_required_staples(
    watchlist_config: WatchlistConfig,
) -> None:
    ids = [item.id for item in watchlist_config.items]
    assert len(ids) == 18
    assert len(ids) == len(set(ids))
    assert set(ids) == EXPECTED_WATCHLIST_IDS
    # lal_atta must precede white_atta so brown/whole wheat matches lal_atta first.
    assert ids.index("lal_atta") < ids.index("white_atta")
    for item in watchlist_config.items:
        assert item.unit_type in ("weight", "volume", "count")
        assert len(item.search_queries) >= 1
        assert len(item.aliases) >= 1
        assert len(item.exclude_keywords) >= 1


def test_delivery_fee_tier_validation() -> None:
    with pytest.raises(ValidationError):
        DeliveryFeeTier(min_order_bdt=1500.0, max_order_bdt=500.0, fee_bdt=30.0)


def test_watchlist_product_validates_is_promo_flag() -> None:
    with pytest.raises(ValidationError, match="is_promo"):
        WatchlistProduct(
            store_id="shwapno",
            external_id="bad-1",
            watchlist_id="sugar",
            name="Fresh Sugar 1kg",
            current_price=120.0,
            original_price=140.0,
            is_promo=False,
            discount_amount=20.0,
            discount_pct=14.3,
            url="https://example.com/bad-1",
            scraped_at=FIXED_TS,
        )


# ---------------------------------------------------------------------------
# exclude_keywords & alias matching
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected_id"),
    [
        ("Aci Pure Brown Atta -1kg", "lal_atta"),
        ("Teer whole wheat atta 2kg bd", "lal_atta"),
        ("Fresh atta white 2kg pkt", "white_atta"),
        ("Miniket Rice Premium Loose Kg", "miniket_rice"),
        ("Chashi Aromatic Rice Chinigura 1kg", "chinigura_rice"),
        ("Aci Pure Suji 500gm", "suji"),
        ("Rupchanda Soyabean Oil 5Ltr", "soybean_oil"),
        ("Radhuni Mustard Oil 500ml", "mustard_oil"),
        ("Fresh Deshi Red Lentil 1 kg", "masoor_dal"),
        ("Chicken Egg (Red) 12pcs", "eggs"),
        ("Aarong UHT Milk Full Cream 1L", "uht_milk"),
        ("Danish Full Cream Milk Powder 500gm", "powder_milk"),
        ("Aarong Dairy Butter 200gm", "butter_ghee"),
        ("Aarong Ghee 200g Can", "butter_ghee"),
        ("Fresh Sugar 1kg pkt", "sugar"),
        ("ACI Pure Salt 1kg", "salt"),
        ("Ispahani Mirzapore Tea 400g", "tea"),
        ("Vim Dishwash Liquid 500ml", "dishwash"),
        ("Rin Power White Detergent 1kg", "laundry_detergent"),
        ("Dettol Liquid Handwash Refill 170ml", "handwash"),
    ],
)
def test_match_watchlist_id_positive(
    watchlist_config: WatchlistConfig, name: str, expected_id: str
) -> None:
    assert match_watchlist_id(name, watchlist_config) == expected_id


@pytest.mark.parametrize(
    "noise_name",
    [
        "Cocola egg noodles 180gm",
        "Dekko Egg Masala Noodles 150gm",
        "Bisk Club Sugar Free Cracker Biscuit 180gm",
        "Parachute Hair Oil 200ml",
        "Radhuni butter chicken masala 45g",
        "Attar Kasturi Kijang-6ml (Malaysia)",
        "Nautilus Lite Tuna Chunk in Soybean oil 185(±)20gm",
        "Golden harvest atta rotti 1200gm bd",
        "Roja Laal Atta Roti-1000g",
        "Dishwash pad colour 4pcs cn",
        "Aci Nutrilife Rice Bran Oil 2ltr",
        "Ama Sugar Free Coffee Sachet 15g",
        "Act II Classic Salted Instant Popcorn 50g",
        "Aarong Tea Tree Face Wash 100ml",
        "Dano captain choco. milk powder 500g",
        "Aci Fun Ghee Toast Biscuit 200gm",
        "Aci Pure Coriander Powder 100gm",
        "Champion Mushroom Choice Whole Can 400gm",
    ],
)
def test_match_watchlist_id_blocks_noise(
    watchlist_config: WatchlistConfig, noise_name: str
) -> None:
    assert match_watchlist_id(noise_name, watchlist_config) is None


# ---------------------------------------------------------------------------
# Store search parsing & regular-vs-promo handling
# ---------------------------------------------------------------------------


def test_shwapno_search_fixture_regular_promo_and_filtering(
    shwapno_search_payload: dict[str, Any],
    watchlist_by_id: dict[str, WatchlistItem],
) -> None:
    raw = ShwapnoAdapter.parse_search_payload(shwapno_search_payload, scraped_at=FIXED_TS)
    assert len(raw) == 10
    assert any(p.sale_price < p.regular_price and p.in_stock for p in raw)
    assert any(p.sale_price == p.regular_price and p.in_stock for p in raw)
    assert any(not p.in_stock for p in raw)

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url).startswith(SHWAPNO_SEARCH_API_URL)
        assert request.url.params.get("pageNumber") == "1"
        return httpx.Response(200, json=shwapno_search_payload)

    clock = FakeClock()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = ShwapnoAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        wl = adapter.search_watchlist([watchlist_by_id["miniket_rice"]])

    assert len(wl) == 6
    assert all(p.in_stock and p.watchlist_id == "miniket_rice" for p in wl)
    assert any(p.is_promo for p in wl)
    assert any(not p.is_promo for p in wl)
    assert all("tuna" not in p.name.lower() for p in wl)


def test_meenabazar_search_fixture_regular_promo_and_post_body(
    meenabazar_search_payload: dict[str, Any],
    watchlist_by_id: dict[str, WatchlistItem],
) -> None:
    raw = MeenaBazarAdapter.parse_search_payload(
        meenabazar_search_payload, scraped_at=FIXED_TS
    )
    assert len(raw) == 10

    seen_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert str(request.url) == MEENABAZAR_SEARCH_URL
        seen_bodies.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(201, json=meenabazar_search_payload)

    clock = FakeClock()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = MeenaBazarAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        wl = adapter.search_watchlist(
            [watchlist_by_id["lal_atta"], watchlist_by_id["white_atta"]]
        )

    assert seen_bodies[0]["SubUnitId"] == 1100
    assert seen_bodies[0]["StartSl"] == 1
    assert len(seen_bodies) == 3  # brown atta, whole wheat atta, atta
    assert len(clock.sleeps) == 2

    by_id = {p.external_id: p for p in wl}
    assert by_id["4422"].watchlist_id == "lal_atta"
    assert by_id["4422"].is_promo is True
    assert by_id["4422"].current_price == 70.0
    assert by_id["4422"].original_price == 75.0
    assert by_id["83744"].watchlist_id == "lal_atta"
    assert by_id["83744"].is_promo is False
    assert by_id["4389"].watchlist_id == "white_atta"
    assert by_id["83742"].watchlist_id == "white_atta"
    assert by_id["83742"].is_promo is False
    # Out-of-stock (76915) and mushroom noise (86367) dropped
    assert "76915" not in by_id
    assert "86367" not in by_id


def test_princebazar_search_fixture_blocks_attar_noise_and_encodes_query(
    princebazar_search_payload: dict[str, Any],
    watchlist_by_id: dict[str, WatchlistItem],
) -> None:
    raw = PrinceBazarAdapter.parse_search_payload(
        princebazar_search_payload, scraped_at=FIXED_TS
    )
    assert len(raw) == 10

    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        assert request.url.params.get("branch_id") == "1"
        return httpx.Response(200, json=princebazar_search_payload)

    clock = FakeClock()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = PrinceBazarAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        wl = adapter.search_watchlist([watchlist_by_id["white_atta"]])

    assert seen_urls == [f"{PRINCEBAZAR_SEARCH_BASE_URL}/atta?branch_id=1"]
    assert len(wl) == 5
    assert all("attar" not in p.name.lower() for p in wl)
    assert all("brown" not in p.name.lower() for p in wl)
    assert all("roti" not in p.name.lower() for p in wl)
    assert any(p.is_promo and p.external_id == "8509" for p in wl)
    assert any(not p.is_promo and p.external_id == "110598" for p in wl)


def test_agora_search_fixture_base64_encodes_and_filters_noise(
    agora_search_html: str,
    watchlist_by_id: dict[str, WatchlistItem],
) -> None:
    expected_q = base64.b64encode(b"whole wheat atta").decode("ascii")
    assert AgoraAdapter.encode_search_query("whole  wheat atta") == expected_q

    seen_params: list[tuple[str | None, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url).startswith(AGORA_SEARCH_URL)
        seen_params.append(
            (request.url.params.get("q"), request.url.params.get("location"))
        )
        return httpx.Response(200, text=agora_search_html)

    clock = FakeClock()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = AgoraAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        wl = adapter.search_watchlist(
            [watchlist_by_id["lal_atta"], watchlist_by_id["white_atta"]]
        )

    assert (expected_q, "Dhaka") in seen_params
    by_id = {p.external_id: p for p in wl}
    assert by_id["10011219"].watchlist_id == "lal_atta"
    assert by_id["10011219"].is_promo is True
    assert by_id["10009426"].watchlist_id == "lal_atta"
    assert by_id["10009426"].is_promo is False
    assert by_id["10000280"].watchlist_id == "white_atta"
    assert by_id["10000280"].is_promo is True
    assert by_id["10003019"].watchlist_id == "white_atta"
    assert by_id["10003019"].is_promo is False
    # Excluded noise and OOS
    assert "10001625" not in by_id  # rotti
    assert "10009285" not in by_id  # egg noodles
    assert "10011956" not in by_id  # OOS


def test_unimart_search_fixture_regular_promo_and_filtering(
    unimart_search_payload: dict[str, Any],
    watchlist_by_id: dict[str, WatchlistItem],
) -> None:
    raw = UnimartAdapter.parse_search_payload(
        unimart_search_payload, scraped_at=FIXED_TS
    )
    assert len(raw) == 12

    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        assert str(request.url).startswith(UNIMART_SEARCH_URL)
        assert request.url.params.get("store_id") == "1"
        assert request.url.params.get("offset") == "1"
        assert request.headers.get("zoneid") == "[1]"
        assert request.headers.get("moduleid") == "1"
        assert request.headers.get("storeid") == "1"
        return httpx.Response(200, json=unimart_search_payload)

    clock = FakeClock()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = UnimartAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        wl = adapter.search_watchlist(
            [
                watchlist_by_id["lal_atta"],
                watchlist_by_id["white_atta"],
                watchlist_by_id["soybean_oil"],
            ]
        )

    assert len(seen_urls) == 4  # brown atta, whole wheat atta, atta, soyabean oil
    by_id = {p.external_id: p for p in wl}
    assert by_id["4450"].watchlist_id == "lal_atta"
    assert by_id["4450"].is_promo is True
    assert by_id["4450"].current_price == 142.5
    assert by_id["4450"].original_price == 150.0
    assert by_id["4449"].watchlist_id == "lal_atta"
    assert by_id["4449"].is_promo is False
    assert by_id["4329"].watchlist_id == "white_atta"
    assert by_id["4329"].is_promo is True
    assert by_id["49076"].watchlist_id == "white_atta"
    assert by_id["49076"].is_promo is False
    assert by_id["4279"].watchlist_id == "soybean_oil"
    assert by_id["4279"].unit_qty == 1.0
    assert by_id["4279"].unit_type == "l"
    # Excluded noise items
    assert "58148" not in by_id  # Jhatpot Atta Roti
    assert "55172" not in by_id  # Attack Liquid Detergent
    assert "55178" not in by_id  # Attack Liquid Detergent


def test_krishibid_search_fixture_filters_oos_noise_and_normalizes_units(
    krishibid_search_payload: dict[str, Any],
    watchlist_by_id: dict[str, WatchlistItem],
) -> None:
    raw = KrishibidBazaarAdapter.parse_search_payload(
        krishibid_search_payload, scraped_at=FIXED_TS
    )
    assert len(raw) == 11

    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        assert str(request.url).startswith(KRISHIBID_SEARCH_BASE_URL)
        assert request.url.params.get("warehouse") == "30"
        return httpx.Response(200, json=krishibid_search_payload)

    clock = FakeClock()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = KrishibidBazaarAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        wl = adapter.search_watchlist(
            [
                watchlist_by_id["lal_atta"],
                watchlist_by_id["white_atta"],
                watchlist_by_id["eggs"],
            ]
        )

    assert len(seen_urls) == 5
    by_id = {p.external_id: p for p in wl}
    assert by_id["7346"].watchlist_id == "lal_atta"
    assert by_id["7346"].unit_qty == 2.0
    assert by_id["7346"].unit_type == "kg"
    assert by_id["962"].watchlist_id == "white_atta"
    assert by_id["99"].watchlist_id == "eggs"
    assert by_id["99"].unit_qty == 12.0
    assert by_id["99"].unit_type == "pc"
    assert by_id["101"].watchlist_id == "eggs"
    assert by_id["101"].unit_qty == 1.0
    assert by_id["101"].unit_type == "pc"
    # Out-of-stock (despite stock_qty="available") and egg noodles noise dropped
    assert "947" not in by_id
    assert "2679" not in by_id
    assert "7595" not in by_id
    assert "4562" not in by_id


def test_zero_result_search_payloads_return_empty_list() -> None:
    assert ShwapnoAdapter.parse_search_payload({"products": []}) == []
    assert (
        MeenaBazarAdapter.parse_search_payload(
            {"code": 201, "status": "success", "data": {"product": [], "nav_search": []}}
        )
        == []
    )
    assert (
        PrinceBazarAdapter.parse_search_payload(
            {"success": True, "data": {"products": []}}
        )
        == []
    )
    assert UnimartAdapter.parse_search_payload({"products": []}) == []
    assert (
        KrishibidBazaarAdapter.parse_search_payload({"getData": {"data": []}}) == []
    )


@pytest.mark.parametrize(
    ("adapter_cls", "bad_payload"),
    [
        (ShwapnoAdapter, {"items": []}),
        (MeenaBazarAdapter, {"status": "failed", "data": None}),
        (MeenaBazarAdapter, {"status": "success", "data": []}),
        (PrinceBazarAdapter, {"success": False, "data": {"products": []}}),
        (PrinceBazarAdapter, {"success": True, "data": []}),
        (UnimartAdapter, {"items": []}),
        (KrishibidBazaarAdapter, {"data": []}),
        (KrishibidBazaarAdapter, {"getData": []}),
    ],
)
def test_parse_search_payload_rejects_schema_change(
    adapter_cls: Any, bad_payload: Any
) -> None:
    with pytest.raises(ValueError):
        adapter_cls.parse_search_payload(bad_payload)


def test_safe_search_watchlist_isolates_403_without_retrying(
    watchlist_by_id: dict[str, WatchlistItem],
) -> None:
    clock = FakeClock()
    attempts = 0

    def forbidden(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(403, text="Forbidden")

    with httpx.Client(transport=httpx.MockTransport(forbidden)) as client:
        adapter = ShwapnoAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        res = adapter.safe_search_watchlist([watchlist_by_id["sugar"]])

    assert res.store_id == "shwapno"
    assert res.status == "failed"
    assert res.products == []
    assert res.error_message is not None and "403" in res.error_message
    assert attempts == 1
    assert clock.sleeps == []


# ---------------------------------------------------------------------------
# BaseAdapter.post_json rate limit & retry policy
# ---------------------------------------------------------------------------


def test_post_json_rate_limits_retries_5xx_and_never_retries_404() -> None:
    clock = FakeClock()
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if request.url.path == "/flaky" and attempts == 1:
            return httpx.Response(503, text="busy")
        if request.url.path == "/missing":
            return httpx.Response(404, text="nope")
        return httpx.Response(201, json={"ok": True})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = PostDummyAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        assert adapter.post_json("https://api.example/flaky", json={"q": "a"}) == {
            "ok": True
        }
        assert attempts == 2
        assert clock.sleeps == [1.5]

        with pytest.raises(httpx.HTTPStatusError):
            adapter.post_json("https://api.example/missing", json={"q": "b"})
        assert attempts == 3
        assert len(clock.sleeps) == 2
        assert DEFAULT_MIN_DELAY_SECONDS <= clock.sleeps[1] <= DEFAULT_MAX_DELAY_SECONDS


# ---------------------------------------------------------------------------
# Deduplication & merge engine
# ---------------------------------------------------------------------------


def test_merge_watchlist_and_promo_dedups_and_prefers_better_price(
    watchlist_config: WatchlistConfig,
) -> None:
    search_item = raw_to_watchlist_product(
        _make_raw(
            store_id="shwapno",
            external_id="shared-1",
            name="Fresh Sugar 1kg",
            regular_price=140.0,
            sale_price=140.0,
        ),
        "sugar",
        source="search",
    )
    promo_same_better = _make_raw(
        store_id="shwapno",
        external_id="shared-1",
        name="Fresh Sugar 1kg",
        regular_price=140.0,
        sale_price=125.0,
    )
    promo_only = _make_raw(
        store_id="shwapno",
        external_id="promo-only-1",
        name="Teer Atta White 2kg",
        regular_price=140.0,
        sale_price=120.0,
    )
    promo_noise = _make_raw(
        store_id="shwapno",
        external_id="noise-1",
        name="Potato Chips 50gm",
        regular_price=50.0,
        sale_price=35.0,
    )
    promo_oos = _make_raw(
        store_id="shwapno",
        external_id="oos-1",
        name="ACI Pure Salt 1kg",
        regular_price=42.0,
        sale_price=38.0,
        in_stock=False,
    )

    merged = merge_watchlist_and_promo(
        [search_item],
        [promo_same_better, promo_only, promo_noise, promo_oos],
        watchlist_config,
    )

    by_id = {p.external_id: p for p in merged}
    assert set(by_id.keys()) == {"shared-1", "promo-only-1"}

    shared = by_id["shared-1"]
    assert shared.source == "both"
    assert shared.is_promo is True
    assert shared.current_price == 125.0
    assert shared.original_price == 140.0
    assert shared.discount_amount == 15.0
    assert shared.unit_price == 125.0

    only = by_id["promo-only-1"]
    assert only.source == "promo"
    assert only.watchlist_id == "white_atta"
    assert only.unit_price == 60.0


def test_matches_watchlist_item_handles_bengali_and_word_boundaries(
    watchlist_by_id: dict[str, WatchlistItem],
) -> None:
    assert matches_watchlist_item("মিনিকেট চাল ৫ কেজি", watchlist_by_id["miniket_rice"])
    assert not matches_watchlist_item(
        "চিনিগুড়া চাল ১ কেজি", watchlist_by_id["sugar"]
    )
    assert not matches_watchlist_item(
        "Eggplant 1kg", watchlist_by_id["eggs"]
    )
