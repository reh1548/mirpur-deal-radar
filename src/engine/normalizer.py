"""Unit parsing and price normalization for English and Bengali product names."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Optional

from src.models import NormalizedDeal, RawProduct, UnitType

BENGALI_DIGIT_TRANSLATION = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

_TOLERANCE_RE = re.compile(r"\(\s*(?:±|\+/-)\s*[^)]*\)")

# Mapping from normalized unit token (NFC, lowercase) -> (base_unit, factor)
UNIT_MAP: dict[str, tuple[UnitType, float]] = {
    # Mass -> kg
    "kg": ("kg", 1.0),
    "kgs": ("kg", 1.0),
    "কেজি": ("kg", 1.0),
    "gram": ("kg", 0.001),
    "grams": ("kg", 0.001),
    "gm": ("kg", 0.001),
    "gms": ("kg", 0.001),
    "g": ("kg", 0.001),
    "গ্রাম": ("kg", 0.001),
    # Volume -> l
    "liter": ("l", 1.0),
    "liters": ("l", 1.0),
    "litre": ("l", 1.0),
    "litres": ("l", 1.0),
    "ltr": ("l", 1.0),
    "ltrs": ("l", 1.0),
    "lit": ("l", 1.0),
    "lits": ("l", 1.0),
    "l": ("l", 1.0),
    "লিটার": ("l", 1.0),
    "মিলিলিটার": ("l", 0.001),
    "মিলি": ("l", 0.001),
    "ml": ("l", 0.001),
    "mls": ("l", 0.001),
    # Count -> pc
    "dozen": ("pc", 12.0),
    "doz": ("pc", 12.0),
    "ডজন": ("pc", 12.0),
    "pieces": ("pc", 1.0),
    "piece": ("pc", 1.0),
    "pcs": ("pc", 1.0),
    "pc": ("pc", 1.0),
    "packs": ("pc", 1.0),
    "pack": ("pc", 1.0),
    "পিস": ("pc", 1.0),
    "টি": ("pc", 1.0),
}

_COUNT_TOKENS = frozenset(
    token for token, (unit_type, _) in UNIT_MAP.items() if unit_type == "pc"
)


def _build_unit_alternation(tokens: Iterable[str], boundary: str) -> str:
    ordered = sorted(tokens, key=len, reverse=True)
    escaped = "|".join(re.escape(token) for token in ordered)
    return f"(?:{escaped}){boundary}"


_ASCII_UNITS = [token for token in UNIT_MAP if token.isascii()]
_BENGALI_UNITS = [token for token in UNIT_MAP if not token.isascii()]
_ASCII_COUNT_UNITS = [token for token in _COUNT_TOKENS if token.isascii()]
_BENGALI_COUNT_UNITS = [token for token in _COUNT_TOKENS if not token.isascii()]

_UNIT_PATTERN = (
    r"(?:"
    + _build_unit_alternation(_ASCII_UNITS, r"(?![a-zA-Z])")
    + r"|"
    + _build_unit_alternation(_BENGALI_UNITS, r"(?![\u0980-\u09FF])")
    + r")"
)

_COUNT_UNIT_PATTERN = (
    r"(?:"
    + _build_unit_alternation(_ASCII_COUNT_UNITS, r"(?![a-zA-Z])")
    + r"|"
    + _build_unit_alternation(_BENGALI_COUNT_UNITS, r"(?![\u0980-\u09FF])")
    + r")"
)

_NUM_PATTERN = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_MULT_SEP = r"\s*[xX×*]\s*"

# e.g. "2 x 5 L", "8 pack x 62 gm", "6x250ml", "3 x 100g"
_MULTIPACK_FIRST_RE = re.compile(
    rf"(?<![a-zA-Z0-9.])(?P<mult>{_NUM_PATTERN})"
    rf"(?:\s*{_COUNT_UNIT_PATTERN})?"
    rf"{_MULT_SEP}"
    rf"(?P<qty>{_NUM_PATTERN})\s*(?P<unit>{_UNIT_PATTERN})",
    re.IGNORECASE,
)

# e.g. "500 gm x 2", "100g x 3 pcs"
_MULTIPACK_SECOND_RE = re.compile(
    rf"(?<![a-zA-Z0-9.])(?P<qty>{_NUM_PATTERN})\s*(?P<unit>{_UNIT_PATTERN})"
    rf"{_MULT_SEP}"
    rf"(?P<mult>{_NUM_PATTERN})"
    rf"(?:\s*{_COUNT_UNIT_PATTERN})?(?![a-zA-Z0-9.])",
    re.IGNORECASE,
)

_SINGLE_UNIT_RE = re.compile(
    rf"(?<![a-zA-Z0-9.])(?P<qty>{_NUM_PATTERN})\s*(?P<unit>{_UNIT_PATTERN})",
    re.IGNORECASE,
)


def normalize_bengali_digits(text: str) -> str:
    """Normalize Unicode to NFC and convert Bengali digits (০-৯) to ASCII (0-9)."""
    return unicodedata.normalize("NFC", text).translate(BENGALI_DIGIT_TRANSLATION)


def _to_float(raw_number: str) -> float:
    return float(raw_number.replace(",", ""))


def _pick_preferred(
    candidates: list[tuple[float, UnitType]],
) -> tuple[Optional[float], Optional[UnitType]]:
    if not candidates:
        return None, None
    for qty, unit_type in candidates:
        if unit_type in ("kg", "l"):
            return round(qty, 6), unit_type
    qty, unit_type = candidates[0]
    return round(qty, 6), unit_type


def _extract_candidates(
    pattern: re.Pattern[str], text: str, *, is_multipack: bool
) -> list[tuple[float, UnitType]]:
    candidates: list[tuple[float, UnitType]] = []
    for match in pattern.finditer(text):
        unit_token = unicodedata.normalize("NFC", match.group("unit").casefold())
        mapping = UNIT_MAP.get(unit_token)
        if mapping is None:
            continue
        unit_type, factor = mapping
        qty = _to_float(match.group("qty"))
        mult = _to_float(match.group("mult")) if is_multipack else 1.0
        total = qty * mult * factor
        if total > 0:
            candidates.append((total, unit_type))
    return candidates


def parse_unit(name: str) -> tuple[Optional[float], Optional[UnitType]]:
    """Parse standardized (unit_qty, unit_type) from a product title.

    Never raises; returns (None, None) when no valid unit can be extracted.
    """
    try:
        if not isinstance(name, str) or not name.strip():
            return None, None

        cleaned = normalize_bengali_digits(name)
        cleaned = _TOLERANCE_RE.sub(" ", cleaned)

        multipack_candidates = _extract_candidates(
            _MULTIPACK_FIRST_RE, cleaned, is_multipack=True
        )
        multipack_candidates.extend(
            _extract_candidates(_MULTIPACK_SECOND_RE, cleaned, is_multipack=True)
        )
        if multipack_candidates:
            return _pick_preferred(multipack_candidates)

        single_candidates = _extract_candidates(
            _SINGLE_UNIT_RE, cleaned, is_multipack=False
        )
        return _pick_preferred(single_candidates)
    except Exception:
        return None, None


def compute_unit_price(
    sale_price: float, unit_qty: Optional[float]
) -> Optional[float]:
    """Compute price per base unit, or None if unit_qty is missing or non-positive."""
    if unit_qty is None or unit_qty <= 0:
        return None
    return round(sale_price / unit_qty, 2)


def normalize_product(
    product: RawProduct, *, is_staple: bool = False
) -> NormalizedDeal:
    """Convert a RawProduct into a NormalizedDeal with discount and unit metrics."""
    discount_amount = round(product.regular_price - product.sale_price, 2)
    discount_pct = round((discount_amount / product.regular_price) * 100, 1)

    unit_qty, unit_type = parse_unit(product.name)
    unit_price = compute_unit_price(product.sale_price, unit_qty)

    if unit_qty is None or unit_type is None or unit_price is None:
        unit_qty = None
        unit_type = None
        unit_price = None

    return NormalizedDeal(
        **product.model_dump(),
        discount_amount=discount_amount,
        discount_pct=discount_pct,
        unit_qty=unit_qty,
        unit_type=unit_type,
        unit_price=unit_price,
        is_staple=is_staple,
    )


def normalize_products(products: Iterable[RawProduct]) -> list[NormalizedDeal]:
    """Normalize an iterable of RawProduct instances."""
    return [normalize_product(product) for product in products]
