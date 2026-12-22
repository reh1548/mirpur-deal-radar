"""Command-line entrypoint for Mirpur Deal Radar."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import logging
import sys
import tempfile
from collections.abc import Sequence
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from pydantic import ValidationError

from src.engine.normalizer import normalize_products
from src.engine.notifier import send_ntfy_notification
from src.engine.scorer import score_deals
from src.engine.watchlist import merge_watchlist_and_promo
from src.models import (
    DEFAULT_STAPLES_PATH,
    DEFAULT_STORES_PATH,
    DEFAULT_WATCHLIST_PATH,
    DealsPayload,
    RawProduct,
    StoreId,
    WatchlistConfig,
    WatchlistProduct,
    load_staples_config,
    load_stores_config,
    load_watchlist_config,
)
from src.scrapers import (
    AdapterResult,
    AgoraAdapter,
    BaseAdapter,
    KrishibidBazaarAdapter,
    MeenaBazarAdapter,
    PrinceBazarAdapter,
    ShwapnoAdapter,
    UnimartAdapter,
    WatchlistAdapterResult,
)

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_PATH = REPO_ROOT / "docs" / "data" / "deals.json"
DEFAULT_SHWAPNO_FIXTURE_PATH = (
    REPO_ROOT / "tests" / "fixtures" / "shwapno_sample.json"
)


def build_live_adapters() -> list[BaseAdapter]:
    """Instantiate all implemented store adapters for a live scrape."""
    return [
        ShwapnoAdapter(),
        AgoraAdapter(),
        MeenaBazarAdapter(),
        PrinceBazarAdapter(),
        UnimartAdapter(),
        KrishibidBazaarAdapter(),
    ]


def load_dry_run_results(
    fixture_path: Path, *, scraped_at: datetime
) -> list[AdapterResult]:
    """Load Shwapno products from a local JSON fixture without network access."""
    with Path(fixture_path).open("r", encoding="utf-8") as handle:
        raw_payload = json.load(handle)

    products = ShwapnoAdapter.parse_payload(raw_payload, scraped_at=scraped_at)
    return [
        AdapterResult(
            store_id="shwapno",
            status="ok",
            products=products,
            error_message=None,
        )
    ]


def _run_single_adapter(
    adapter: BaseAdapter,
    watchlist_config: WatchlistConfig,
) -> tuple[AdapterResult, WatchlistAdapterResult]:
    """Run promo scrape and watchlist search sequentially for a single domain."""
    promo_result = adapter.safe_scrape()
    watchlist_result = adapter.safe_search_watchlist(watchlist_config)
    return promo_result, watchlist_result


def write_deals_payload(payload: DealsPayload, output_path: Path) -> Path:
    """Serialize, re-validate, and atomically write DealsPayload JSON."""
    target = Path(output_path)
    json_text = payload.model_dump_json(indent=2) + "\n"
    # Re-validate the exact serialized output before touching disk.
    DealsPayload.model_validate_json(json_text)

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(json_text)
        # Handle is closed here so replace() succeeds on Windows.
        tmp_path.replace(target)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

    return target


def run_pipeline(
    *,
    dry_run: bool = False,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    fixture_path: Path = DEFAULT_SHWAPNO_FIXTURE_PATH,
    stores_config_path: Path = DEFAULT_STORES_PATH,
    staples_config_path: Path = DEFAULT_STAPLES_PATH,
    watchlist_config_path: Path = DEFAULT_WATCHLIST_PATH,
    adapters: Optional[Sequence[BaseAdapter]] = None,
    generated_at: Optional[datetime] = None,
) -> DealsPayload:
    """Execute scraping (or fixture loading), normalization, scoring, and output."""
    stores_config = load_stores_config(stores_config_path)
    staples_config = load_staples_config(staples_config_path)
    watchlist_config = load_watchlist_config(watchlist_config_path)
    now = generated_at if generated_at is not None else datetime.now(timezone.utc)

    watchlist_results: list[WatchlistAdapterResult] = []
    if dry_run:
        logger.info("Running dry-run using fixture: %s", fixture_path)
        results = load_dry_run_results(fixture_path, scraped_at=now)
    else:
        adapter_list = list(adapters) if adapters is not None else build_live_adapters()
        logger.info("Running live scrape with %d adapter(s)", len(adapter_list))
        with ExitStack() as stack:
            managed = [stack.enter_context(adapter) for adapter in adapter_list]
            if len(managed) > 1:
                with concurrent.futures.ThreadPoolExecutor(
                    max_workers=len(managed)
                ) as executor:
                    paired = list(
                        executor.map(
                            lambda adapter: _run_single_adapter(
                                adapter, watchlist_config
                            ),
                            managed,
                        )
                    )
            else:
                paired = [
                    _run_single_adapter(adapter, watchlist_config)
                    for adapter in managed
                ]
            results = [pair[0] for pair in paired]
            watchlist_results = [pair[1] for pair in paired]

    raw_products: list[RawProduct] = []
    store_errors: dict[StoreId, str] = {}
    seen_stores: set[StoreId] = set()

    for result in results:
        seen_stores.add(result.store_id)
        if result.status == "ok":
            raw_products.extend(result.products)
        else:
            store_errors[result.store_id] = result.error_message or "Scrape failed"

    search_products: list[WatchlistProduct] = []
    watchlist_statuses: dict[StoreId, Literal["ok", "failed", "skipped"]] = {}
    watchlist_errors: dict[StoreId, str] = {}

    for wl_result in watchlist_results:
        watchlist_statuses[wl_result.store_id] = wl_result.status
        if wl_result.status == "ok":
            search_products.extend(wl_result.products)
        else:
            watchlist_errors[wl_result.store_id] = (
                wl_result.error_message or "Watchlist search failed"
            )

    missing_reason = (
        "Skipped in dry-run (no fixture)" if dry_run else "Adapter not implemented"
    )
    for store_id in stores_config:
        if store_id not in seen_stores:
            store_errors[store_id] = missing_reason
        if store_id not in watchlist_statuses:
            watchlist_statuses[store_id] = "skipped"

    merged_watchlist = merge_watchlist_and_promo(
        search_products,
        raw_products,
        watchlist_config,
    )

    normalized = normalize_products(raw_products)
    payload = score_deals(
        normalized,
        stores_config,
        staples_config,
        store_errors=store_errors,
        generated_at=now,
        watchlist_config=watchlist_config,
        watchlist_products=merged_watchlist,
        watchlist_statuses=watchlist_statuses,
        watchlist_errors=watchlist_errors,
    )
    write_deals_payload(payload, output_path)
    if not dry_run:
        send_ntfy_notification(payload, stores_config=stores_config)
    return payload


def format_run_summary(
    payload: DealsPayload, *, output_path: Path, dry_run: bool
) -> str:
    """Format an ASCII-only summary of the completed pipeline run."""
    mode = "dry-run" if dry_run else "live"
    lines = [
        f"Mirpur Deal Radar [{mode}] -> {output_path}",
        (
            f"Generated at: {payload.generated_at.isoformat()} | "
            f"top_deals={len(payload.top_deals)} | "
            f"staple_deals={len(payload.staple_deals)} | "
            f"watchlist_products={len(payload.watchlist_products)}"
        ),
    ]
    for summary in payload.store_summaries:
        wl_info = f"watchlist={summary.watchlist_status}({summary.watchlist_sku_count})"
        if summary.status == "ok":
            worth = "worth_it" if summary.worth_the_trip else "skip"
            lines.append(
                f"  - {summary.store_id}: ok | deals={summary.deal_count} | "
                f"{wl_info} | "
                f"staple_savings={summary.staple_savings_total:.2f} | "
                f"net={summary.net_trip_value:+.2f} | {worth}"
            )
        else:
            lines.append(
                f"  - {summary.store_id}: failed | {wl_info} | "
                f"{summary.error_message or 'unknown error'}"
            )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Build the argparse parser for the Mirpur Deal Radar CLI."""
    parser = argparse.ArgumentParser(
        prog="python -m src.cli",
        description="Mirpur Deal Radar grocery deal pipeline CLI.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser(
        "run",
        help="Run the scrape, normalize, score, and JSON output pipeline.",
    )
    run_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run offline against tests/fixtures/shwapno_sample.json.",
    )
    run_parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help=f"Output JSON path (default: {DEFAULT_OUTPUT_PATH}).",
    )
    run_parser.add_argument(
        "--fixture",
        type=Path,
        default=DEFAULT_SHWAPNO_FIXTURE_PATH,
        help=f"Shwapno JSON fixture for --dry-run (default: {DEFAULT_SHWAPNO_FIXTURE_PATH}).",
    )
    run_parser.add_argument(
        "--stores-config",
        type=Path,
        default=DEFAULT_STORES_PATH,
        help=f"Path to stores.json (default: {DEFAULT_STORES_PATH}).",
    )
    run_parser.add_argument(
        "--staples-config",
        type=Path,
        default=DEFAULT_STAPLES_PATH,
        help=f"Path to staples.json (default: {DEFAULT_STAPLES_PATH}).",
    )
    run_parser.add_argument(
        "--watchlist-config",
        type=Path,
        default=DEFAULT_WATCHLIST_PATH,
        help=f"Path to watchlist.json (default: {DEFAULT_WATCHLIST_PATH}).",
    )
    run_parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default="INFO",
        help="Logging verbosity (default: INFO).",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Parse CLI arguments, execute the requested command, and return exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(levelname)s %(name)s: %(message)s",
    )

    if args.command == "run":
        try:
            payload = run_pipeline(
                dry_run=args.dry_run,
                output_path=args.output,
                fixture_path=args.fixture,
                stores_config_path=args.stores_config,
                staples_config_path=args.staples_config,
                watchlist_config_path=args.watchlist_config,
            )
        except (FileNotFoundError, json.JSONDecodeError, ValueError, ValidationError) as exc:
            logger.error("Pipeline failed: %s", exc)
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        print(
            format_run_summary(payload, output_path=args.output, dry_run=args.dry_run)
        )
        return 0

    parser.error(f"Unsupported command: {args.command}")
    return 2  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())
