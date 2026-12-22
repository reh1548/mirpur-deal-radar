"""Offline tests for src/cli.py (dry-run, live mocked transport, errors)."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, ClassVar

import httpx
import pytest

from src import cli
from src.models import DealsPayload, RawProduct, StoreId
from src.scrapers import (
    AgoraAdapter,
    BaseAdapter,
    KrishibidBazaarAdapter,
    MeenaBazarAdapter,
    PrinceBazarAdapter,
    ShwapnoAdapter,
    UnimartAdapter,
)

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "shwapno_sample.json"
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


class StubAdapter(BaseAdapter):
    """Concrete BaseAdapter returning prebuilt products or raising an exception."""

    store_id: ClassVar[StoreId] = "princebazar"

    def __init__(
        self,
        *,
        products: list[RawProduct] | None = None,
        error: Exception | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._products = products or []
        self._error = error

    def scrape(self) -> list[RawProduct]:
        if self._error is not None:
            raise self._error
        return list(self._products)


@pytest.fixture(autouse=True)
def _clear_notifier_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    monkeypatch.delenv("PWA_URL", raising=False)
    monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)


@pytest.fixture(scope="module")
def shwapno_fixture() -> dict[str, Any]:
    with FIXTURE_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _sample_product(
    store_id: StoreId = "princebazar", external_id: str = "ext-1"
) -> RawProduct:
    return RawProduct(
        store_id=store_id,
        external_id=external_id,
        name="Miniket Rice 5 kg",
        regular_price=400.0,
        sale_price=320.0,
        in_stock=True,
        url="https://example.com/miniket-5kg",
        image_url=None,
        scraped_at=FIXED_TS,
    )


def test_dry_run_end_to_end_writes_valid_deals_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail_if_called(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Dry-run must never scrape or open httpx.Client")

    monkeypatch.setattr(ShwapnoAdapter, "scrape", fail_if_called)
    monkeypatch.setattr(httpx, "Client", fail_if_called)
    monkeypatch.setattr(httpx, "post", fail_if_called)

    output_path = tmp_path / "nested" / "data" / "deals.json"
    exit_code = cli.main(["run", "--dry-run", "--output", str(output_path)])

    assert exit_code == 0
    assert output_path.is_file()
    raw_text = output_path.read_text(encoding="utf-8")
    payload = DealsPayload.model_validate_json(raw_text)

    assert len(payload.top_deals) == 36
    assert len(payload.staple_deals) == 20
    assert all(deal.is_staple and deal.in_stock for deal in payload.staple_deals)

    ranking_keys = [
        (-deal.discount_pct, -deal.discount_amount) for deal in payload.top_deals
    ]
    assert ranking_keys == sorted(ranking_keys)

    by_store = {s.store_id: s for s in payload.store_summaries}
    assert set(by_store.keys()) == {
        "shwapno",
        "meenabazar",
        "agora",
        "princebazar",
        "unimart",
        "krishibidbazaar",
    }

    shwapno = by_store["shwapno"]
    assert shwapno.status == "ok"
    assert shwapno.deal_count == 36
    assert shwapno.staple_savings_total == 434.0
    assert shwapno.net_trip_value == 354.0
    assert shwapno.worth_the_trip is True
    assert shwapno.error_message is None
    assert shwapno.watchlist_status == "skipped"

    for store_id in ("meenabazar", "agora", "princebazar", "unimart", "krishibidbazaar"):
        summary = by_store[store_id]
        assert summary.status == "failed"
        assert summary.error_message is not None
        assert "dry-run" in summary.error_message.lower()
        assert summary.watchlist_status == "skipped"

    assert len(payload.stores) == 6
    assert len(payload.watchlist) == 18

    stdout = capsys.readouterr().out
    assert "dry-run" in stdout
    assert "shwapno: ok" in stdout
    assert stdout.isascii()


def test_module_invocation_dry_run_subprocess(tmp_path: Path) -> None:
    output_path = tmp_path / "deals.json"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.cli",
            "run",
            "--dry-run",
            "--output",
            str(output_path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert proc.returncode == 0, proc.stderr
    assert "dry-run" in proc.stdout
    assert "shwapno" in proc.stdout
    assert output_path.is_file()
    payload = DealsPayload.model_validate_json(output_path.read_text(encoding="utf-8"))
    assert len(payload.top_deals) == 36
    assert len(payload.staple_deals) == 20


def test_live_mode_with_mocked_shwapno_transport(
    tmp_path: Path,
    shwapno_fixture: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    clock = FakeClock()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=shwapno_fixture)

    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport)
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
    payload = DealsPayload.model_validate_json(output_path.read_text(encoding="utf-8"))
    assert len(payload.top_deals) == 36
    assert len(payload.staple_deals) == 20

    by_store = {s.store_id: s for s in payload.store_summaries}
    assert by_store["shwapno"].status == "ok"
    assert by_store["shwapno"].deal_count == 36

    for store_id in ("meenabazar", "agora", "princebazar", "unimart", "krishibidbazaar"):
        summary = by_store[store_id]
        assert summary.status == "failed"
        assert summary.error_message == "Adapter not implemented"

    stdout = capsys.readouterr().out
    assert "[live]" in stdout
    assert "shwapno: ok" in stdout


def test_live_mode_partial_failure_is_isolated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FakeClock()

    def forbidden(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="Forbidden")

    client = httpx.Client(transport=httpx.MockTransport(forbidden))
    try:
        failing_shwapno = ShwapnoAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        healthy_prince = StubAdapter(products=[_sample_product(store_id="princebazar")])
        monkeypatch.setattr(
            cli, "build_live_adapters", lambda: [failing_shwapno, healthy_prince]
        )

        output_path = tmp_path / "partial_deals.json"
        exit_code = cli.main(["run", "--output", str(output_path)])
    finally:
        client.close()

    assert exit_code == 0
    payload = DealsPayload.model_validate_json(output_path.read_text(encoding="utf-8"))
    assert len(payload.top_deals) == 1
    assert payload.top_deals[0].store_id == "princebazar"

    by_store = {s.store_id: s for s in payload.store_summaries}
    assert by_store["shwapno"].status == "failed"
    assert by_store["shwapno"].error_message is not None
    assert "403" in by_store["shwapno"].error_message
    assert by_store["princebazar"].status == "ok"
    assert by_store["princebazar"].deal_count == 1


def test_live_mode_total_failure_still_writes_valid_empty_payload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FakeClock()

    def forbidden(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="Blocked")

    client = httpx.Client(transport=httpx.MockTransport(forbidden))
    try:
        failing_shwapno = ShwapnoAdapter(
            client=client,
            sleep_fn=clock.sleep,
            monotonic_fn=clock.monotonic,
        )
        monkeypatch.setattr(cli, "build_live_adapters", lambda: [failing_shwapno])

        output_path = tmp_path / "failed_deals.json"
        exit_code = cli.main(["run", "--output", str(output_path)])
    finally:
        client.close()

    assert exit_code == 0
    payload = DealsPayload.model_validate_json(output_path.read_text(encoding="utf-8"))
    assert payload.top_deals == []
    assert payload.staple_deals == []

    by_store = {s.store_id: s for s in payload.store_summaries}
    assert by_store["shwapno"].status == "failed"
    assert by_store["shwapno"].error_message is not None
    assert "403" in by_store["shwapno"].error_message


def test_live_mode_closes_owned_adapter_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = StubAdapter(products=[_sample_product(store_id="princebazar")])
    assert adapter._owns_client is True
    assert adapter._client.is_closed is False

    monkeypatch.setattr(cli, "build_live_adapters", lambda: [adapter])

    output_path = tmp_path / "closed_check.json"
    cli.run_pipeline(dry_run=False, output_path=output_path, generated_at=FIXED_TS)

    assert adapter._client.is_closed is True


def test_dry_run_missing_fixture_returns_error_without_creating_output(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing_fixture = tmp_path / "does_not_exist.json"
    output_path = tmp_path / "deals.json"

    exit_code = cli.main(
        [
            "run",
            "--dry-run",
            "--fixture",
            str(missing_fixture),
            "--output",
            str(output_path),
        ]
    )

    assert exit_code == 1
    assert not output_path.exists()
    assert "Error:" in capsys.readouterr().err


@pytest.mark.parametrize(
    "bad_content",
    [
        "{not valid json",
        json.dumps({"items": []}),
    ],
)
def test_dry_run_bad_fixture_returns_error_without_creating_output(
    tmp_path: Path,
    bad_content: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fixture_path = tmp_path / "bad_fixture.json"
    fixture_path.write_text(bad_content, encoding="utf-8")
    output_path = tmp_path / "deals.json"

    exit_code = cli.main(
        [
            "run",
            "--dry-run",
            "--fixture",
            str(fixture_path),
            "--output",
            str(output_path),
        ]
    )

    assert exit_code == 1
    assert not output_path.exists()
    assert "Error:" in capsys.readouterr().err


def test_cli_requires_subcommand() -> None:
    with pytest.raises(SystemExit) as exc_info:
        cli.main([])
    assert exc_info.value.code != 0


def test_build_live_adapters_registers_all_implemented_stores() -> None:
    adapters = cli.build_live_adapters()
    try:
        assert [type(a) for a in adapters] == [
            ShwapnoAdapter,
            AgoraAdapter,
            MeenaBazarAdapter,
            PrinceBazarAdapter,
            UnimartAdapter,
            KrishibidBazaarAdapter,
        ]
        assert [a.store_id for a in adapters] == [
            "shwapno",
            "agora",
            "meenabazar",
            "princebazar",
            "unimart",
            "krishibidbazaar",
        ]
    finally:
        for adapter in adapters:
            adapter.close()
