"""Offline unit tests for config loading and src/engine/scorer.py."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.engine.normalizer import normalize_product
from src.engine.scorer import (
    filter_deals,
    is_staple_product,
    match_staple_category,
    rank_deals,
    score_deals,
    summarize_store,
)
from src.models import (
    DealsPayload,
    NormalizedDeal,
    RawProduct,
    StaplesConfig,
    StoreConfig,
    StoreId,
    load_staples_config,
    load_stores_config,
)

FIXED_TS = datetime(2026, 12, 19, 2, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def stores_config() -> dict[StoreId, StoreConfig]:
    return load_stores_config()


@pytest.fixture(scope="module")
def staples_config() -> StaplesConfig:
    return load_staples_config()


def _make_deal(
    *,
    store_id: StoreId = "shwapno",
    external_id: str = "d-1",
    name: str = "Miniket Rice 5 kg",
    regular_price: float = 400.0,
    sale_price: float = 350.0,
    in_stock: bool = True,
    is_staple: bool = False,
) -> NormalizedDeal:
    raw = RawProduct(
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
    return normalize_product(raw, is_staple=is_staple)


def test_load_stores_config_matches_spec(
    stores_config: dict[StoreId, StoreConfig],
) -> None:
    assert set(stores_config.keys()) == {
        "shwapno",
        "meenabazar",
        "agora",
        "princebazar",
        "unimart",
        "krishibidbazaar",
    }

    shwapno = stores_config["shwapno"]
    assert shwapno.shop_url == "https://www.shwapno.com"
    assert shwapno.online_only is False
    assert shwapno.transport_cost == 80.0
    assert shwapno.rickshaw_round_trip_bdt == 80.0
    assert shwapno.hassle_buffer_bdt == 150.0
    assert shwapno.branch_pinned is False
    assert shwapno.supports_free_pickup is False
    assert shwapno.free_delivery_threshold == 1500.0
    assert shwapno.calculate_delivery_fee(0.0) == 60.0
    assert shwapno.calculate_delivery_fee(1499.99) == 60.0
    assert shwapno.calculate_delivery_fee(1500.0) == 0.0

    meena = stores_config["meenabazar"]
    assert meena.shop_url == "https://meenabazaronline.com"
    assert meena.online_only is False
    assert meena.transport_cost == 90.0
    assert meena.rickshaw_round_trip_bdt == 90.0
    assert meena.hassle_buffer_bdt == 150.0
    assert meena.branch_pinned is True
    assert meena.supports_free_pickup is True
    assert meena.free_delivery_threshold == 1500.0
    assert meena.calculate_delivery_fee(499.99) == 40.0
    assert meena.calculate_delivery_fee(500.0) == 30.0
    assert meena.calculate_delivery_fee(1499.99) == 30.0
    assert meena.calculate_delivery_fee(1500.0) == 0.0

    agora = stores_config["agora"]
    assert agora.shop_url == "https://agorasuperstores.com"
    assert agora.online_only is False
    assert agora.transport_cost == 100.0
    assert agora.rickshaw_round_trip_bdt == 100.0
    assert agora.hassle_buffer_bdt == 150.0
    assert agora.branch_pinned is False
    assert agora.supports_free_pickup is False
    assert agora.free_delivery_threshold is None
    assert agora.calculate_delivery_fee(100.0) == 60.0
    assert agora.calculate_delivery_fee(5000.0) == 60.0

    prince = stores_config["princebazar"]
    assert prince.shop_url == "https://princebazarbd.com"
    assert prince.online_only is False
    assert prince.location == "Mirpur Block-B"
    assert prince.transport_cost == 70.0
    assert prince.rickshaw_round_trip_bdt == 70.0
    assert prince.hassle_buffer_bdt == 150.0
    assert prince.branch_pinned is True
    assert prince.supports_free_pickup is False
    assert prince.free_delivery_threshold == 1450.0
    assert prince.calculate_delivery_fee(1449.99) == 60.0
    assert prince.calculate_delivery_fee(1450.0) == 0.0

    unimart = stores_config["unimart"]
    assert unimart.shop_url == "https://www.unimart.online"
    assert unimart.online_only is True
    assert unimart.branch_pinned is False
    assert unimart.transport_type == "delivery"
    assert unimart.transport_cost == 80.0
    assert unimart.rickshaw_round_trip_bdt is None
    assert unimart.hassle_buffer_bdt == 150.0
    assert unimart.supports_free_pickup is False
    assert unimart.free_delivery_threshold is None
    assert unimart.calculate_delivery_fee(0.0) == 80.0
    assert unimart.calculate_delivery_fee(5000.0) == 80.0

    kb = stores_config["krishibidbazaar"]
    assert kb.shop_url == "https://krishibidbazaar.com"
    assert kb.online_only is True
    assert kb.branch_pinned is True
    assert kb.transport_type == "delivery"
    assert kb.transport_cost == 50.0
    assert kb.rickshaw_round_trip_bdt is None
    assert kb.hassle_buffer_bdt == 150.0
    assert kb.supports_free_pickup is False
    assert kb.free_delivery_threshold is None
    assert kb.calculate_delivery_fee(0.0) == 50.0
    assert kb.calculate_delivery_fee(5000.0) == 50.0


def test_load_staples_config_has_all_10_categories(
    staples_config: StaplesConfig,
) -> None:
    category_ids = {category.id for category in staples_config.categories}
    assert category_ids == {
        "rice",
        "soybean_oil",
        "egg",
        "chicken",
        "lentil",
        "milk",
        "onion",
        "potato",
        "sugar",
        "flour",
    }


@pytest.mark.parametrize(
    ("name", "expected_category"),
    [
        ("Teer Miniket Rice 5 kg", "rice"),
        ("মিনিকেট চাল ৫ কেজি", "rice"),
        ("Rupchanda Soybean Oil 5 L", "soybean_oil"),
        ("স\u09af\u09bcাবিন তেল ৫ লিটার", "soybean_oil"),
        ("স\u09dfাবিন তেল ২ লিটার", "soybean_oil"),
        ("Farm Brown Eggs 12 pcs", "egg"),
        ("লাল ডিম ১২ পিস", "egg"),
        ("Broiler Chicken Skin Off 1 kg", "chicken"),
        ("সোনালী মুরগি ১ কেজি", "chicken"),
        ("Deshi Masoor Dal 1 kg", "lentil"),
        ("মসুর ডাল ৫০০ গ্রাম", "lentil"),
        ("Aarong Liquid Milk 1 L", "milk"),
        ("তরল দুধ ১ লিটার", "milk"),
        ("Deshi Onion 1 kg", "onion"),
        ("পেঁ\u09af\u09bcাজ ১ কেজি", "onion"),
        ("পেঁ\u09dfাজ ১ কেজি", "onion"),
        ("Fresh Diamond Potato 2 kg", "potato"),
        ("দেশি আলু ২ কেজি", "potato"),
        ("Fresh Refined Sugar 1 kg", "sugar"),
        ("চিনি ১ কেজি", "sugar"),
        ("Teer Atta Flour 2 kg", "flour"),
        ("আটা ২ কেজি", "flour"),
    ],
)
def test_match_staple_category_positive(
    staples_config: StaplesConfig, name: str, expected_category: str
) -> None:
    assert match_staple_category(name, staples_config) == expected_category
    assert is_staple_product(name, staples_config) is True


@pytest.mark.parametrize(
    "name",
    [
        "Special Price Shampoo 200 ml",
        "Veggie Burger Patty 400 gm",
        "Fresh Eggplant 1 kg",
        "Parachute Hair Oil 200 ml",
        "নারকেল তেল ২০০ মিলি",
        "Lay's Potato Chips 50 gm",
        "Dairy Milk Chocolate 100 gm",
        "Sugar Free Biscuit 250 gm",
        "Chicken Flavor Noodles 8 pack",
        "Onion Rings 150 gm",
        "ডালডা ৫০০ গ্রাম",
    ],
)
def test_match_staple_category_rejects_false_positives(
    staples_config: StaplesConfig, name: str
) -> None:
    assert match_staple_category(name, staples_config) is None
    assert is_staple_product(name, staples_config) is False


def test_filter_deals_drops_oos_and_trivial_discounts() -> None:
    oos = _make_deal(external_id="oos", in_stock=False, regular_price=500.0, sale_price=300.0)
    trivial = _make_deal(external_id="triv", regular_price=200.0, sale_price=192.0)  # 4%, 8 BDT
    pct_ok = _make_deal(external_id="pct", regular_price=100.0, sale_price=94.0)  # 6%, 6 BDT
    amt_ok = _make_deal(external_id="amt", regular_price=1000.0, sale_price=980.0)  # 2%, 20 BDT
    boundary_both_fail = _make_deal(
        external_id="edge", regular_price=300.0, sale_price=286.0
    )  # 4.7%, 14 BDT

    kept = filter_deals([oos, trivial, pct_ok, amt_ok, boundary_both_fail])
    assert [deal.external_id for deal in kept] == ["pct", "amt"]


def test_rank_deals_sort_order_and_limit() -> None:
    d_low = _make_deal(external_id="low", regular_price=100.0, sale_price=90.0)  # 10%, 10 BDT
    d_tie_small = _make_deal(external_id="tie-s", regular_price=200.0, sale_price=160.0)  # 20%, 40 BDT
    d_tie_big = _make_deal(external_id="tie-b", regular_price=500.0, sale_price=400.0)  # 20%, 100 BDT
    d_top = _make_deal(external_id="top", regular_price=100.0, sale_price=70.0)  # 30%, 30 BDT

    ranked = rank_deals([d_low, d_tie_small, d_tie_big, d_top])
    assert [deal.external_id for deal in ranked] == ["top", "tie-b", "tie-s", "low"]

    many_deals = [
        _make_deal(external_id=f"m-{i}", regular_price=100.0, sale_price=90.0 - (i * 0.1))
        for i in range(120)
    ]
    assert len(rank_deals(many_deals, limit=100)) == 100


def test_summarize_store_break_even_logic(
    stores_config: dict[StoreId, StoreConfig],
) -> None:
    shwapno = stores_config["shwapno"]  # transport_cost = 80.0

    worth_deals = [
        _make_deal(store_id="shwapno", external_id="1", regular_price=500.0, sale_price=400.0, is_staple=True),
        _make_deal(store_id="shwapno", external_id="2", regular_price=300.0, sale_price=100.0, is_staple=False),
        _make_deal(store_id="shwapno", external_id="3", regular_price=200.0, sale_price=100.0, in_stock=False, is_staple=True),
        _make_deal(store_id="agora", external_id="4", regular_price=500.0, sale_price=300.0, is_staple=True),
    ]
    summary = summarize_store(shwapno, worth_deals)
    assert summary.status == "ok"
    assert summary.deal_count == 2  # only in-stock shwapno items
    assert summary.staple_savings_total == 100.0
    assert summary.net_trip_value == 20.0
    assert summary.worth_the_trip is True

    exact_breakeven = [
        _make_deal(store_id="shwapno", external_id="eq", regular_price=500.0, sale_price=420.0, is_staple=True),
    ]
    summary_eq = summarize_store(shwapno, exact_breakeven)
    assert summary_eq.staple_savings_total == 80.0
    assert summary_eq.net_trip_value == 0.0
    assert summary_eq.worth_the_trip is False

    not_worth = [
        _make_deal(store_id="shwapno", external_id="nw", regular_price=500.0, sale_price=450.0, is_staple=True),
    ]
    summary_nw = summarize_store(shwapno, not_worth)
    assert summary_nw.staple_savings_total == 50.0
    assert summary_nw.net_trip_value == -30.0
    assert summary_nw.worth_the_trip is False

    failed = summarize_store(
        shwapno, worth_deals, status="failed", error_message="HTTP 403 Forbidden"
    )
    assert failed.status == "failed"
    assert failed.error_message == "HTTP 403 Forbidden"
    assert failed.deal_count == 0
    assert failed.staple_savings_total == 0.0
    assert failed.net_trip_value == -80.0
    assert failed.worth_the_trip is False


def test_score_deals_end_to_end_and_json_roundtrip(
    stores_config: dict[StoreId, StoreConfig],
    staples_config: StaplesConfig,
) -> None:
    deals = [
        _make_deal(store_id="princebazar", external_id="p1", name="Rupchanda Soybean Oil 5 L", regular_price=900.0, sale_price=800.0),
        _make_deal(store_id="shwapno", external_id="s1", name="Miniket Rice 5 kg", regular_price=400.0, sale_price=360.0),
        _make_deal(store_id="shwapno", external_id="s2", name="Potato Chips 50 gm", regular_price=50.0, sale_price=35.0),
        _make_deal(store_id="shwapno", external_id="s3", name="Sugar 1 kg", regular_price=140.0, sale_price=137.0),  # trivial
        _make_deal(store_id="meenabazar", external_id="m1", name="Broiler Chicken 1 kg", regular_price=220.0, sale_price=180.0, in_stock=False),
    ]

    payload = score_deals(
        deals,
        stores_config,
        staples_config,
        store_errors={"agora": "Request timed out"},
        generated_at=FIXED_TS,
    )

    assert len(payload.top_deals) == 3
    assert [deal.external_id for deal in payload.top_deals] == ["s2", "p1", "s1"]
    assert [deal.external_id for deal in payload.staple_deals] == ["p1", "s1"]

    by_store = {summary.store_id: summary for summary in payload.store_summaries}
    assert by_store["princebazar"].status == "ok"
    assert by_store["princebazar"].staple_savings_total == 100.0
    assert by_store["princebazar"].net_trip_value == 30.0
    assert by_store["princebazar"].worth_the_trip is True

    assert by_store["shwapno"].status == "ok"
    assert by_store["shwapno"].deal_count == 2
    assert by_store["shwapno"].staple_savings_total == 40.0
    assert by_store["shwapno"].worth_the_trip is False

    assert by_store["meenabazar"].status == "ok"
    assert by_store["meenabazar"].deal_count == 0
    assert by_store["meenabazar"].worth_the_trip is False

    assert by_store["agora"].status == "failed"
    assert by_store["agora"].error_message == "Request timed out"
    assert by_store["agora"].worth_the_trip is False

    roundtripped = DealsPayload.model_validate_json(payload.model_dump_json())
    assert roundtripped == payload
    assert {s.store_id: s.shop_url for s in roundtripped.stores} == {
        store_id: cfg.shop_url for store_id, cfg in stores_config.items()
    }


def test_store_config_shop_url_optional_and_explicit() -> None:
    default_store = StoreConfig(
        store_id="shwapno",
        display_name="Shwapno",
        location="Mirpur",
        transport_type="rickshaw_rt",
        transport_cost=80.0,
    )
    assert default_store.shop_url is None

    explicit_store = StoreConfig(
        store_id="shwapno",
        display_name="Shwapno",
        location="Mirpur",
        transport_type="rickshaw_rt",
        transport_cost=80.0,
        shop_url="https://www.shwapno.com",
    )
    assert explicit_store.shop_url == "https://www.shwapno.com"

