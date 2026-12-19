"""Mocked offline tests for src/engine/notifier.py and CLI integration."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest

from src import cli
from src.engine.notifier import (
    DEFAULT_PRIORITY,
    DEFAULT_TAGS,
    DEFAULT_TIMEOUT_SECONDS,
    DEFAULT_TITLE,
    build_ntfy_headers,
    format_notification_body,
    send_ntfy_notification,
    should_send_notification,
)
from src.models import (
    DealsPayload,
    NormalizedDeal,
    StoreConfig,
    StoreId,
    StoreSummary,
    load_stores_config,
)
from src.scrapers import ShwapnoAdapter

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "shwapno_sample.json"
FRIDAY_TS = datetime(2026, 12, 18, 2, 0, tzinfo=timezone.utc)  # Friday 08:00 BST
SATURDAY_TS = datetime(2026, 12, 19, 2, 0, tzinfo=timezone.utc)  # Saturday 08:00 BST
FIXED_TS = FRIDAY_TS
SECRET_TOPIC = "mirpur-radar-secret-topic-98765"
SAMPLE_PWA_URL = "https://example.github.io/mirpur-deal-radar/"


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


@pytest.fixture(autouse=True)
def _clear_notifier_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    monkeypatch.delenv("PWA_URL", raising=False)
    monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)


@pytest.fixture(scope="module")
def shwapno_fixture() -> dict[str, Any]:
    with FIXTURE_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _make_staple_deal(store_id: StoreId, external_id: str) -> NormalizedDeal:
    return NormalizedDeal(
        store_id=store_id,
        external_id=external_id,
        name="Miniket Rice 5 kg",
        regular_price=400.0,
        sale_price=320.0,
        in_stock=True,
        url=f"https://example.com/{store_id}/{external_id}",
        image_url=None,
        scraped_at=FIXED_TS,
        discount_amount=80.0,
        discount_pct=20.0,
        unit_qty=5.0,
        unit_type="kg",
        unit_price=64.0,
        is_staple=True,
    )


def _make_payload(*, generated_at: datetime = FIXED_TS) -> DealsPayload:
    summaries = [
        StoreSummary(
            store_id="chaldal",
            status="ok",
            error_message=None,
            deal_count=10,
            transport_cost=59.0,
            staple_savings_total=184.5,
            net_trip_value=125.5,
            worth_the_trip=True,
        ),
        StoreSummary(
            store_id="shwapno",
            status="ok",
            error_message=None,
            deal_count=5,
            transport_cost=80.0,
            staple_savings_total=434.0,
            net_trip_value=354.0,
            worth_the_trip=True,
        ),
        StoreSummary(
            store_id="meenabazar",
            status="ok",
            error_message=None,
            deal_count=2,
            transport_cost=90.0,
            staple_savings_total=31.0,
            net_trip_value=-59.0,
            worth_the_trip=False,
        ),
        StoreSummary(
            store_id="agora",
            status="failed",
            error_message="HTTPStatusError: 403",
            deal_count=0,
            transport_cost=100.0,
            staple_savings_total=0.0,
            net_trip_value=-100.0,
            worth_the_trip=False,
        ),
    ]
    staples = [
        _make_staple_deal("chaldal", "c-1"),
        _make_staple_deal("shwapno", "s-1"),
        _make_staple_deal("shwapno", "s-2"),
    ]
    return DealsPayload(
        generated_at=generated_at,
        store_summaries=summaries,
        top_deals=staples,
        staple_deals=staples,
    )


def test_format_notification_body_includes_verdicts_savings_and_staple_counts() -> None:
    payload = _make_payload()
    stores_config = load_stores_config()

    body = format_notification_body(payload, stores_config=stores_config)

    assert body.isascii()
    assert body.splitlines() == [
        "Net Landed Verdict (2026-12-18)",
        "Chaldal: worth_it (+125.50 BDT net, 1 staple)",
        "Shwapno: worth_it (+354 BDT net, 2 staples)",
        "Meena Bazar: skip (-59 BDT net, 0 staples)",
        "Agora: skip [failed] (-100 BDT net, 0 staples)",
    ]


def test_format_notification_body_fallback_names_and_empty_summaries() -> None:
    payload = _make_payload()
    body = format_notification_body(payload)
    assert "Meena Bazar: skip (-59 BDT net, 0 staples)" in body

    custom_config: dict[StoreId, StoreConfig] = {
        "chaldal": StoreConfig(
            store_id="chaldal",
            display_name="Chaldal Express",
            location="Online",
            transport_type="delivery",
            transport_cost=59.0,
        )
    }
    custom_body = format_notification_body(payload, stores_config=custom_config)
    assert "Chaldal Express: worth_it (+125.50 BDT net, 1 staple)" in custom_body
    assert "Shwapno: worth_it (+354 BDT net, 2 staples)" in custom_body

    empty_payload = DealsPayload(
        generated_at=FIXED_TS,
        store_summaries=[],
        top_deals=[],
        staple_deals=[],
    )
    assert format_notification_body(empty_payload).splitlines() == [
        "Net Landed Verdict (2026-12-18)",
        "No store data available.",
    ]


def test_build_ntfy_headers_with_and_without_pwa_url() -> None:
    without_click = build_ntfy_headers()
    assert without_click == {
        "Title": DEFAULT_TITLE,
        "Priority": DEFAULT_PRIORITY,
        "Tags": DEFAULT_TAGS,
    }
    assert "Click" not in without_click

    blank_click = build_ntfy_headers(pwa_url="   ")
    assert "Click" not in blank_click

    with_click = build_ntfy_headers(pwa_url=f"  {SAMPLE_PWA_URL}  ")
    assert with_click == {
        "Title": DEFAULT_TITLE,
        "Priority": DEFAULT_PRIORITY,
        "Tags": DEFAULT_TAGS,
        "Click": SAMPLE_PWA_URL,
    }


@pytest.mark.parametrize("topic_value", [None, "", "   ", "///"])
def test_send_ntfy_notification_skips_when_topic_unset_or_blank(
    topic_value: str | None,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    if topic_value is not None:
        monkeypatch.setenv("NTFY_TOPIC", topic_value)

    calls: list[dict[str, Any]] = []

    def fake_post(*args: Any, **kwargs: Any) -> httpx.Response:
        calls.append({"args": args, "kwargs": kwargs})
        raise AssertionError("httpx.post must not be called when NTFY_TOPIC is unset")

    monkeypatch.setattr(httpx, "post", fake_post)

    with caplog.at_level(logging.INFO, logger="src.engine.notifier"):
        sent = send_ntfy_notification(_make_payload())

    assert sent is False
    assert calls == []
    assert "skipping ntfy notification" in caplog.text.lower()


def test_send_ntfy_notification_posts_once_without_click_when_pwa_url_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NTFY_TOPIC", SECRET_TOPIC)
    calls: list[dict[str, Any]] = []

    def fake_post(url: str, **kwargs: Any) -> httpx.Response:
        calls.append({"url": url, "kwargs": kwargs})
        request = httpx.Request("POST", url)
        return httpx.Response(200, request=request, text="ok")

    monkeypatch.setattr(httpx, "post", fake_post)

    sent = send_ntfy_notification(_make_payload())

    assert sent is True
    assert len(calls) == 1
    call = calls[0]
    assert call["url"] == f"https://ntfy.sh/{SECRET_TOPIC}"
    assert call["kwargs"]["timeout"] == DEFAULT_TIMEOUT_SECONDS
    assert call["kwargs"]["headers"] == {
        "Title": "Mirpur Deal Radar",
        "Priority": "default",
        "Tags": "shopping_cart",
    }
    assert "Click" not in call["kwargs"]["headers"]
    assert "Shwapno: worth_it (+354 BDT net, 2 staples)" in call["kwargs"]["content"]


def test_send_ntfy_notification_includes_click_and_normalizes_env_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NTFY_TOPIC", f"  /{SECRET_TOPIC}/  ")
    monkeypatch.setenv("PWA_URL", f"  {SAMPLE_PWA_URL}  ")
    calls: list[dict[str, Any]] = []

    def fake_post(url: str, **kwargs: Any) -> httpx.Response:
        calls.append({"url": url, "kwargs": kwargs})
        request = httpx.Request("POST", url)
        return httpx.Response(200, request=request, text="ok")

    monkeypatch.setattr(httpx, "post", fake_post)

    sent = send_ntfy_notification(_make_payload())

    assert sent is True
    assert len(calls) == 1
    assert calls[0]["url"] == f"https://ntfy.sh/{SECRET_TOPIC}"
    assert calls[0]["kwargs"]["headers"]["Click"] == SAMPLE_PWA_URL


def test_send_ntfy_notification_handles_http_500_without_leaking_topic(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("NTFY_TOPIC", SECRET_TOPIC)

    def fake_post(url: str, **kwargs: Any) -> httpx.Response:
        request = httpx.Request("POST", url)
        return httpx.Response(500, request=request, text="Server Error")

    monkeypatch.setattr(httpx, "post", fake_post)

    with caplog.at_level(logging.WARNING, logger="src.engine.notifier"):
        sent = send_ntfy_notification(_make_payload())

    assert sent is False
    assert "500" in caplog.text
    assert SECRET_TOPIC not in caplog.text


def test_send_ntfy_notification_handles_timeout_without_leaking_topic(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("NTFY_TOPIC", SECRET_TOPIC)

    def fake_post(url: str, **kwargs: Any) -> httpx.Response:
        raise httpx.TimeoutException(
            f"Timed out posting to {url}",
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", fake_post)

    with caplog.at_level(logging.WARNING, logger="src.engine.notifier"):
        sent = send_ntfy_notification(_make_payload())

    assert sent is False
    assert "TimeoutException" in caplog.text
    assert SECRET_TOPIC not in caplog.text


def test_cli_dry_run_never_sends_notification_even_when_env_set(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NTFY_TOPIC", SECRET_TOPIC)
    monkeypatch.setenv("PWA_URL", SAMPLE_PWA_URL)

    def fail_if_called(*args: Any, **kwargs: Any) -> httpx.Response:
        raise AssertionError("Dry-run must never call httpx.post")

    monkeypatch.setattr(httpx, "post", fail_if_called)

    output_path = tmp_path / "deals.json"
    exit_code = cli.main(["run", "--dry-run", "--output", str(output_path)])

    assert exit_code == 0
    assert output_path.is_file()


def test_cli_live_run_sends_single_ntfy_notification(
    tmp_path: Path,
    shwapno_fixture: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NTFY_TOPIC", SECRET_TOPIC)
    monkeypatch.setenv("PWA_URL", SAMPLE_PWA_URL)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")

    clock = FakeClock()
    post_calls: list[dict[str, Any]] = []

    def fake_post(url: str, **kwargs: Any) -> httpx.Response:
        post_calls.append({"url": url, "kwargs": kwargs})
        return httpx.Response(200, request=httpx.Request("POST", url), text="ok")

    monkeypatch.setattr(httpx, "post", fake_post)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=shwapno_fixture)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        adapter = ShwapnoAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        monkeypatch.setattr(cli, "build_live_adapters", lambda: [adapter])

        output_path = tmp_path / "live_deals.json"
        exit_code = cli.main(["run", "--output", str(output_path)])
    finally:
        client.close()

    assert exit_code == 0
    assert output_path.is_file()
    assert len(post_calls) == 1
    assert post_calls[0]["url"] == f"https://ntfy.sh/{SECRET_TOPIC}"
    assert post_calls[0]["kwargs"]["headers"] == {
        "Title": "Mirpur Deal Radar",
        "Priority": "default",
        "Tags": "shopping_cart",
        "Click": SAMPLE_PWA_URL,
    }
    body = post_calls[0]["kwargs"]["content"]
    assert "Shwapno: worth_it (+354 BDT net, 20 staples)" in body
    assert "Chaldal: skip [failed] (-59 BDT net, 0 staples)" in body
    assert "Meena Bazar: skip [failed] (-90 BDT net, 0 staples)" in body
    assert "Agora: skip [failed] (-100 BDT net, 0 staples)" in body
    assert "Prince Bazar: skip [failed] (-70 BDT net, 0 staples)" in body
    assert "Daily Shopping: skip [failed] (-70 BDT net, 0 staples)" in body


def test_cli_live_run_skips_notification_when_topic_unset(
    tmp_path: Path,
    shwapno_fixture: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_called(*args: Any, **kwargs: Any) -> httpx.Response:
        raise AssertionError("httpx.post must not be called when NTFY_TOPIC is unset")

    monkeypatch.setattr(httpx, "post", fail_if_called)

    clock = FakeClock()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=shwapno_fixture)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        adapter = ShwapnoAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        monkeypatch.setattr(cli, "build_live_adapters", lambda: [adapter])

        output_path = tmp_path / "live_deals.json"
        exit_code = cli.main(["run", "--output", str(output_path)])
    finally:
        client.close()

    assert exit_code == 0
    assert output_path.is_file()


def test_cli_live_run_succeeds_when_ntfy_times_out(
    tmp_path: Path,
    shwapno_fixture: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NTFY_TOPIC", SECRET_TOPIC)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")

    def timeout_post(url: str, **kwargs: Any) -> httpx.Response:
        raise httpx.TimeoutException(
            "Timed out", request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(httpx, "post", timeout_post)

    clock = FakeClock()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=shwapno_fixture)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        adapter = ShwapnoAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        monkeypatch.setattr(cli, "build_live_adapters", lambda: [adapter])

        output_path = tmp_path / "live_deals.json"
        exit_code = cli.main(["run", "--output", str(output_path)])
    finally:
        client.close()

    assert exit_code == 0
    assert output_path.is_file()
    DealsPayload.model_validate_json(output_path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Friday-only / manual workflow_dispatch notification gating
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("day_of_month", "expected"),
    [
        (14, False),  # Monday
        (15, False),  # Tuesday
        (16, False),  # Wednesday
        (17, False),  # Thursday
        (18, True),   # Friday
        (19, False),  # Saturday
        (20, False),  # Sunday
    ],
)
@pytest.mark.parametrize("event_name", [None, "schedule"])
def test_should_send_notification_weekday_gating(
    day_of_month: int,
    expected: bool,
    event_name: str | None,
) -> None:
    ts = datetime(2026, 12, day_of_month, 2, 0, tzinfo=timezone.utc)
    assert should_send_notification(now=ts, event_name=event_name) is expected


def test_should_send_notification_respects_dhaka_bst_midnight_boundary() -> None:
    # Thursday 18:30 UTC == Friday 00:30 BST -> allowed
    thu_late_utc = datetime(2026, 12, 17, 18, 30, tzinfo=timezone.utc)
    assert should_send_notification(now=thu_late_utc, event_name="schedule") is True

    # Friday 18:30 UTC == Saturday 00:30 BST -> gated off
    fri_late_utc = datetime(2026, 12, 18, 18, 30, tzinfo=timezone.utc)
    assert should_send_notification(now=fri_late_utc, event_name="schedule") is False


@pytest.mark.parametrize(
    "event_value",
    ["workflow_dispatch", "WORKFLOW_DISPATCH", "  workflow_dispatch  "],
)
def test_should_send_notification_allows_manual_workflow_dispatch(
    event_value: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GITHUB_EVENT_NAME", event_value)
    assert should_send_notification(now=SATURDAY_TS) is True


def test_should_send_notification_force_overrides_weekday() -> None:
    assert (
        should_send_notification(now=SATURDAY_TS, event_name="schedule", force=True)
        is True
    )


@pytest.mark.parametrize("event_name", [None, "schedule"])
def test_send_ntfy_notification_skips_on_non_friday_without_leaking_topic(
    event_name: str | None,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("NTFY_TOPIC", SECRET_TOPIC)
    if event_name is not None:
        monkeypatch.setenv("GITHUB_EVENT_NAME", event_name)

    def fail_if_called(*args: Any, **kwargs: Any) -> httpx.Response:
        raise AssertionError("httpx.post must not be called on non-Friday schedules")

    monkeypatch.setattr(httpx, "post", fail_if_called)

    with caplog.at_level(logging.INFO, logger="src.engine.notifier"):
        sent = send_ntfy_notification(_make_payload(generated_at=SATURDAY_TS))

    assert sent is False
    assert "skipping ntfy notification" in caplog.text.lower()
    assert SECRET_TOPIC not in caplog.text


def test_send_ntfy_notification_sends_on_friday_and_manual_dispatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NTFY_TOPIC", SECRET_TOPIC)
    calls: list[str] = []

    def fake_post(url: str, **kwargs: Any) -> httpx.Response:
        calls.append(url)
        return httpx.Response(200, request=httpx.Request("POST", url), text="ok")

    monkeypatch.setattr(httpx, "post", fake_post)

    assert (
        send_ntfy_notification(
            _make_payload(generated_at=FRIDAY_TS), event_name="schedule"
        )
        is True
    )
    assert (
        send_ntfy_notification(
            _make_payload(generated_at=SATURDAY_TS), event_name="workflow_dispatch"
        )
        is True
    )
    assert len(calls) == 2


@pytest.mark.parametrize(
    ("generated_at", "event_name", "expected_posts"),
    [
        (SATURDAY_TS, "schedule", 0),
        (FRIDAY_TS, "schedule", 1),
        (SATURDAY_TS, "workflow_dispatch", 1),
    ],
)
def test_cli_run_pipeline_ntfy_gating(
    tmp_path: Path,
    shwapno_fixture: dict[str, Any],
    generated_at: datetime,
    event_name: str,
    expected_posts: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NTFY_TOPIC", SECRET_TOPIC)
    monkeypatch.setenv("GITHUB_EVENT_NAME", event_name)

    post_calls: list[str] = []

    def fake_post(url: str, **kwargs: Any) -> httpx.Response:
        post_calls.append(url)
        return httpx.Response(200, request=httpx.Request("POST", url), text="ok")

    monkeypatch.setattr(httpx, "post", fake_post)

    clock = FakeClock()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=shwapno_fixture)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        adapter = ShwapnoAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        output_path = tmp_path / "gated_deals.json"
        cli.run_pipeline(
            dry_run=False,
            output_path=output_path,
            adapters=[adapter],
            generated_at=generated_at,
        )
    finally:
        client.close()

    assert output_path.is_file()
    DealsPayload.model_validate_json(output_path.read_text(encoding="utf-8"))
    assert len(post_calls) == expected_posts
