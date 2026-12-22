"""ntfy.sh notification sender for Mirpur Deal Radar."""

from __future__ import annotations

import logging
import os
from collections import Counter
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx

from src.models import DealsPayload, StoreConfig, StoreId

logger = logging.getLogger(__name__)

NTFY_BASE_URL = "https://ntfy.sh"
DEFAULT_TITLE = "Mirpur Deal Radar"
DEFAULT_PRIORITY = "default"
DEFAULT_TAGS = "shopping_cart"
DEFAULT_TIMEOUT_SECONDS = 15.0
DHAKA_TZ = timezone(timedelta(hours=6))
FRIDAY_WEEKDAY = 4

STORE_DISPLAY_NAMES: dict[str, str] = {
    "shwapno": "Shwapno",
    "meenabazar": "Meena Bazar",
    "agora": "Agora",
    "princebazar": "Prince Bazar",
    "unimart": "Unimart Online",
    "krishibidbazaar": "Krishibid Bazaar",
}


def should_send_notification(
    *,
    now: Optional[datetime] = None,
    event_name: Optional[str] = None,
    force: bool = False,
) -> bool:
    """Allow ntfy push alerts only on Fridays (BST) or manual workflow_dispatch."""
    if force:
        return True

    resolved_event = (
        os.environ.get("GITHUB_EVENT_NAME") if event_name is None else event_name
    )
    if (resolved_event or "").strip().lower() == "workflow_dispatch":
        return True

    timestamp = now if now is not None else datetime.now(timezone.utc)
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(DHAKA_TZ).weekday() == FRIDAY_WEEKDAY


def _format_signed_bdt(amount: float) -> str:
    """Format a signed BDT amount without unnecessary decimal places."""
    rounded = round(amount, 2)
    if rounded == int(rounded):
        return f"{int(rounded):+d} BDT"
    return f"{rounded:+.2f} BDT"


def format_notification_body(
    payload: DealsPayload,
    *,
    stores_config: Optional[Mapping[StoreId, StoreConfig]] = None,
) -> str:
    """Format a concise ASCII plain-text Net Landed Verdict summary."""
    staple_counts = Counter(deal.store_id for deal in payload.staple_deals)
    date_str = payload.generated_at.strftime("%Y-%m-%d")
    lines = [f"Net Landed Verdict ({date_str})"]

    if not payload.store_summaries:
        lines.append("No store data available.")
        return "\n".join(lines)

    for summary in payload.store_summaries:
        if stores_config is not None and summary.store_id in stores_config:
            display_name = stores_config[summary.store_id].display_name
        else:
            display_name = STORE_DISPLAY_NAMES.get(summary.store_id, summary.store_id)

        staple_count = staple_counts.get(summary.store_id, 0)
        staple_label = "staple" if staple_count == 1 else "staples"
        net_str = _format_signed_bdt(summary.net_trip_value)

        if summary.status == "ok":
            verdict = "worth_it" if summary.worth_the_trip else "skip"
            lines.append(
                f"{display_name}: {verdict} ({net_str} net, {staple_count} {staple_label})"
            )
        else:
            lines.append(
                f"{display_name}: skip [failed] ({net_str} net, {staple_count} {staple_label})"
            )

    return "\n".join(lines)


def build_ntfy_headers(*, pwa_url: Optional[str] = None) -> dict[str, str]:
    """Build HTTP headers for an ntfy.sh POST notification."""
    headers: dict[str, str] = {
        "Title": DEFAULT_TITLE,
        "Priority": DEFAULT_PRIORITY,
        "Tags": DEFAULT_TAGS,
    }
    cleaned_url = (pwa_url or "").strip()
    if cleaned_url:
        headers["Click"] = cleaned_url
    return headers


def send_ntfy_notification(
    payload: DealsPayload,
    *,
    stores_config: Optional[Mapping[StoreId, StoreConfig]] = None,
    topic: Optional[str] = None,
    pwa_url: Optional[str] = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    base_url: str = NTFY_BASE_URL,
    event_name: Optional[str] = None,
    force: bool = False,
) -> bool:
    """Send a single ntfy.sh notification summarizing the deals payload.

    Reads ``NTFY_TOPIC``, optional ``PWA_URL``, and ``GITHUB_EVENT_NAME`` from
    environment variables when not passed explicitly. Alerts are gated to
    Fridays (Asia/Dhaka BST) or manual ``workflow_dispatch`` runs unless
    ``force=True``. Returns ``False`` (without raising) when ``NTFY_TOPIC`` is
    unset, gated out, or delivery fails, and never logs the secret topic or
    full URL.
    """
    resolved_topic = os.environ.get("NTFY_TOPIC") if topic is None else topic
    cleaned_topic = (resolved_topic or "").strip().strip("/")
    if not cleaned_topic:
        logger.info("NTFY_TOPIC is not set; skipping ntfy notification.")
        return False

    if not should_send_notification(
        now=payload.generated_at,
        event_name=event_name,
        force=force,
    ):
        logger.info(
            "Skipping ntfy notification: alerts are gated to Fridays (BST) or manual workflow_dispatch."
        )
        return False

    resolved_pwa_url = os.environ.get("PWA_URL") if pwa_url is None else pwa_url
    url = f"{base_url.rstrip('/')}/{cleaned_topic}"
    headers = build_ntfy_headers(pwa_url=resolved_pwa_url)
    body = format_notification_body(payload, stores_config=stores_config)

    try:
        response = httpx.post(url, content=body, headers=headers, timeout=timeout)
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        logger.warning(
            "ntfy notification failed with HTTP %d.",
            exc.response.status_code,
        )
        return False
    except httpx.HTTPError as exc:
        logger.warning(
            "ntfy notification failed (%s).",
            type(exc).__name__,
        )
        return False

    logger.info("Sent ntfy notification successfully.")
    return True
