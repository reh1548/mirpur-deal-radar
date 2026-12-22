"""Offline unit tests for src/engine/normalizer.py and data contracts."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from src.engine.normalizer import (
    compute_unit_price,
    normalize_bengali_digits,
    normalize_product,
    normalize_products,
    parse_unit,
)
from src.models import NormalizedDeal, RawProduct

FIXED_TS = datetime(2026, 12, 19, 2, 0, tzinfo=timezone.utc)


def _make_raw(
    *,
    name: str = "Miniket Rice 5 kg",
    regular_price: float = 400.0,
    sale_price: float = 360.0,
    store_id: str = "shwapno",
    external_id: str = "p-1",
    in_stock: bool = True,
    url: str = "https://example.com/item",
    image_url: str | None = "https://example.com/item.jpg",
    scraped_at: datetime = FIXED_TS,
) -> RawProduct:
    return RawProduct(
        store_id=store_id,
        external_id=external_id,
        name=name,
        regular_price=regular_price,
        sale_price=sale_price,
        in_stock=in_stock,
        url=url,
        image_url=image_url,
        scraped_at=scraped_at,
    )


def test_normalize_bengali_digits() -> None:
    assert normalize_bengali_digits("০১২৩৪৫৬৭৮৯") == "0123456789"
    assert normalize_bengali_digits("সয়াবিন তেল ৫ লিটার") == "সয়াবিন তেল 5 লিটার"
    assert normalize_bengali_digits("১২.৫ kg") == "12.5 kg"


@pytest.mark.parametrize(
    ("title", "expected_qty", "expected_unit"),
    [
        # Mass — English & Bengali
        ("Miniket Rice 5 kg", 5.0, "kg"),
        ("Basmati Rice 2.5 KG", 2.5, "kg"),
        ("Red Lentil 500 g", 0.5, "kg"),
        ("Red Lentil 500 gm", 0.5, "kg"),
        ("Turmeric Powder 200 gram", 0.2, "kg"),
        ("Turmeric Powder 250 grams", 0.25, "kg"),
        ("Fresh Sugar 1,000 gm", 1.0, "kg"),
        ("মিনিকেট চাল ৫ কেজি", 5.0, "kg"),
        ("মসুর ডাল ৫০০ গ্রাম", 0.5, "kg"),
        # Volume — English & Bengali
        ("Soybean Oil 1 l", 1.0, "l"),
        ("Soybean Oil 5 ltr", 5.0, "l"),
        ("FRESH SOYABEAN OIL 1LIT", 1.0, "l"),
        ("Milk 1.25L", 1.25, "l"),
        ("Cooking Oil 2 liter", 2.0, "l"),
        ("Cooking Oil 2 litre", 2.0, "l"),
        ("Juice 250 ml", 0.25, "l"),
        ("সয়াবিন তেল ৫ লিটার", 5.0, "l"),
        ("গোলাপজল ২০০ মিলি", 0.2, "l"),
        ("দুধ ২৫০ মিলিলিটার", 0.25, "l"),
        # Count — English & Bengali
        ("Chicken Eggs (Deshi) 1 dozen", 12.0, "pc"),
        ("Brown Eggs 12 pcs", 12.0, "pc"),
        ("Single Egg 1 pc", 1.0, "pc"),
        ("Noodles 1 pack", 1.0, "pc"),
        ("ডিম ১২ পিস", 12.0, "pc"),
        ("ডিম ৪ টি", 4.0, "pc"),
        # Multipacks
        ("Soybean Oil 2 x 5 L", 10.0, "l"),
        ("Biscuit 8 pack x 62 gm", 0.496, "kg"),
        ("Soft Drink 6x250ml", 1.5, "l"),
        ("Soap 3 x 100g", 0.3, "kg"),
        ("Lentil 500 gm x 2", 1.0, "kg"),
        # Tolerance & priority edge cases
        ("Fresh Potato 1 kg (± 50 gm)", 1.0, "kg"),
        ("Deshi Onion 500 gm (+/- 20 gm)", 0.5, "kg"),
        ("0g Added Sugar Milk 1L", 1.0, "l"),
        ("Aarong UHT Milk 1L (1 Pack)", 1.0, "l"),
        # Non-matches / boundary guards
        ("0g Sugar", None, None),
        ("2 Lemon Juice", None, None),
        ("5 Green Apple", None, None),
        ("Vitamin B12 Supplement", None, None),
        ("১ টিন দুধ", None, None),
        ("Special Combo Offer", None, None),
        ("", None, None),
        ("   ", None, None),
        ("!!! 🔥🔥🔥", None, None),
    ],
)
def test_parse_unit(
    title: str, expected_qty: float | None, expected_unit: str | None
) -> None:
    qty, unit = parse_unit(title)
    assert unit == expected_unit
    if expected_qty is None:
        assert qty is None
    else:
        assert qty == pytest.approx(expected_qty)


def test_parse_unit_never_crashes_on_non_string() -> None:
    assert parse_unit(None) == (None, None)  # type: ignore[arg-type]


def test_compute_unit_price() -> None:
    assert compute_unit_price(360.0, 5.0) == 72.0
    assert compute_unit_price(100.0, 0.3) == pytest.approx(333.33)
    assert compute_unit_price(100.0, None) is None
    assert compute_unit_price(100.0, 0.0) is None
    assert compute_unit_price(100.0, -1.0) is None


def test_normalize_product_with_unit() -> None:
    raw = _make_raw(name="Soybean Oil 5 লিটার", regular_price=900.0, sale_price=825.0)
    deal = normalize_product(raw)
    assert deal.discount_amount == 75.0
    assert deal.discount_pct == 8.3
    assert deal.unit_qty == 5.0
    assert deal.unit_type == "l"
    assert deal.unit_price == 165.0
    assert deal.is_staple is False


def test_normalize_product_without_unit() -> None:
    raw = _make_raw(name="Mystery Value Bundle", regular_price=200.0, sale_price=150.0)
    deal = normalize_product(raw, is_staple=True)
    assert deal.discount_amount == 50.0
    assert deal.discount_pct == 25.0
    assert deal.unit_qty is None
    assert deal.unit_type is None
    assert deal.unit_price is None
    assert deal.is_staple is True


def test_normalize_products_batch() -> None:
    raws = [
        _make_raw(external_id="1", name="Egg 12 pcs", regular_price=160.0, sale_price=144.0),
        _make_raw(external_id="2", name="Potato 1 kg", regular_price=60.0, sale_price=50.0),
    ]
    deals = normalize_products(raws)
    assert len(deals) == 2
    assert deals[0].unit_type == "pc"
    assert deals[1].unit_type == "kg"


def test_raw_product_validation_errors() -> None:
    with pytest.raises(ValidationError):
        _make_raw(regular_price=0.0, sale_price=0.0)

    with pytest.raises(ValidationError):
        _make_raw(regular_price=100.0, sale_price=-5.0)

    with pytest.raises(ValidationError):
        _make_raw(regular_price=100.0, sale_price=120.0)

    with pytest.raises(ValidationError):
        _make_raw(store_id="pandamart")

    with pytest.raises(ValidationError):
        _make_raw(scraped_at=datetime(2026, 12, 19, 2, 0))


def test_normalized_deal_unit_field_consistency() -> None:
    base = _make_raw().model_dump()
    with pytest.raises(ValidationError):
        NormalizedDeal(
            **base,
            discount_amount=40.0,
            discount_pct=10.0,
            unit_qty=5.0,
            unit_type=None,
            unit_price=None,
        )

    with pytest.raises(ValidationError):
        NormalizedDeal(
            **base,
            discount_amount=40.0,
            discount_pct=10.0,
            unit_qty=5.0,
            unit_type="kg",
            unit_price=None,
        )
