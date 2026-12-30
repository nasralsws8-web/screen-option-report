#!/usr/bin/env python3
"""
Experimental four-stage pipeline orchestrator.

For each ticker in the locked universe:
  Yahoo intraday bars + option chain → Stage1 (SPUS) → Stage2 → Stage3 → Stage4

Does not modify cheap_options_screener_v3.py or overwrite options_v3_results.csv.
Persists separate JSONL under signal/out, contract/out, recommendation/out, tracking/out.
No Telegram.

Stock quote time and option last-trade time are logged separately.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SIGNAL_DIR = ROOT / "signal"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(SIGNAL_DIR) not in sys.path:
    sys.path.insert(0, str(SIGNAL_DIR))

from contract.select import select_contract  # noqa: E402
from recommendation.build import RecommendationError, build_recommendation  # noqa: E402
from recommendation.dedup import skip_new_recommendation_reason  # noqa: E402
from recommendation.sharia import inactive_reason as stage3_inactive_reason  # noqa: E402
from recommendation.sharia import trading_is_active  # noqa: E402
from tracking.log import log_recommendation  # noqa: E402
from tracking.open_recs import open_recommendation_symbols  # noqa: E402

from live_stage1 import build_live_stage1_signal  # noqa: E402
from spus import MIN_EQUITY_TICKERS, load_spus_snapshot  # noqa: E402

from stage_pipeline.follow_up import follow_up_open_recommendations  # noqa: E402
from stage_pipeline.nyse_calendar import (  # noqa: E402
    in_recommendation_window,
    should_run_follow_up,
)
from stage_pipeline.yahoo_fetch import (  # noqa: E402
    fetch_intraday_bars,
    fetch_option_candidates,
    option_timing_from_candidates,
)

MARKET_TZ = ZoneInfo("America/New_York")
logger = logging.getLogger("stage_pipeline.run_stages")

DEFAULT_UNIVERSE = (
    "NVDA",
    "AMD",
    "MU",
    "INTC",
    "TSM",
    "MRVL",
    "AAPL",
    "MSFT",
    "GOOGL",
    "META",
    "TSLA",
    "AMZN",
)

OUT_SIGNAL = ROOT / "signal" / "out" / "signals.jsonl"
OUT_CONTRACT = ROOT / "contract" / "out" / "contracts.jsonl"
OUT_RECOMMENDATION = ROOT / "recommendation" / "out" / "recommendations.jsonl"
OUT_TRACKING = ROOT / "tracking" / "out" / "tracking.jsonl"

MAX_STOCK_QUOTE_AGE_MINUTES = 20.0


def _append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
        handle.write("\n")


def ensure_jsonl_files(*paths: Path) -> None:
    """Create empty JSONL files (and parents) so git pathspecs never miss."""
    for path in paths:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.touch()


def _now_ny() -> datetime:
    return datetime.now(MARKET_TZ)


def run_pipeline(
    *,
    tickers: Sequence[str] = DEFAULT_UNIVERSE,
    signal_time: Optional[datetime] = None,
    scan_run_id: Optional[str] = None,
    delay_between: float = 0.30,
    signal_path: Path = OUT_SIGNAL,
    contract_path: Path = OUT_CONTRACT,
    recommendation_path: Path = OUT_RECOMMENDATION,
    tracking_path: Path = OUT_TRACKING,
    spus_csv_text: Optional[str] = None,
    fetch_market: bool = True,
    archive_dir: Optional[Path] = None,
    min_equity_tickers: int = MIN_EQUITY_TICKERS,
    follow_up: bool = True,
) -> dict[str, Any]:
    """Run stages 1→4 for each ticker. Returns a summary dict."""
    # Always materialize the four outputs so the workflow commit pathspecs
    # succeed even when Stage2/3/4 never write a row.
    ensure_jsonl_files(
        signal_path, contract_path, recommendation_path, tracking_path
    )
    when = signal_time or _now_ny()
    if when.tzinfo is None:
        when = when.replace(tzinfo=MARKET_TZ)
    when = when.astimezone(MARKET_TZ)
    run_id = scan_run_id or f"stage_pipeline:{when.isoformat(timespec='seconds')}"
    allow_new_recs = in_recommendation_window(when)

    spus = load_spus_snapshot(
        today=when.date(),
        archive_dir=archive_dir,
        csv_text=spus_csv_text,
        fetch=spus_csv_text is None,
        min_equity_tickers=min_equity_tickers,
    )
    logger.info(
        "SPUS status=%s as_of=%s tickers=%d window=%s",
        spus.status,
        spus.as_of_date,
        len(spus.tickers),
        allow_new_recs,
    )

    summary: dict[str, Any] = {
        "scan_run_id": run_id,
        "signal_time": when.isoformat(timespec="seconds"),
        "spus_status": spus.status,
        "spus_as_of": None if spus.as_of_date is None else spus.as_of_date.isoformat(),
        "spus_ticker_count": len(spus.tickers),
        "recommendation_window": allow_new_recs,
        "symbols": [],
        "counts": {
            "signals": 0,
            "contracts_passed": 0,
            "recommendations": 0,
            "tracking": 0,
            "skipped_new_rec": 0,
            "follow_up": 0,
            "closed": 0,
        },
        "follow_up": None,
    }

    if follow_up and fetch_market and should_run_follow_up(when):
        fu = follow_up_open_recommendations(
            tracking_path=Path(tracking_path),
            recommendation_path=Path(recommendation_path),
            now=when,
            delay_between=delay_between,
        )
        summary["follow_up"] = fu
        summary["counts"]["follow_up"] = fu.get("followed", 0)
        summary["counts"]["closed"] = fu.get("closed", 0)
    elif follow_up and not should_run_follow_up(when):
        summary["follow_up"] = {"skipped": "non_trading_day"}

    open_symbols = open_recommendation_symbols(
        Path(tracking_path), Path(recommendation_path)
    )

    for i, raw_sym in enumerate(tickers):
        sym = str(raw_sym).upper().strip()
        if not sym:
            continue
        if i and fetch_market and delay_between > 0:
            time.sleep(delay_between)

        bars = []
        stock_timing = None
        spot = None
        if fetch_market:
            try:
                bars, stock_timing, spot = fetch_intraday_bars(sym, now=when)
            except Exception as exc:
                logger.warning("bar fetch failed %s: %s", sym, exc)
                bars, stock_timing, spot = [], None, None

        stock_ts = stock_timing.quote_time if stock_timing else None
        stock_age = stock_timing.age_minutes if stock_timing else None

        signal = build_live_stage1_signal(
            symbol=sym,
            signal_time=when,
            bars=bars,
            spus=spus,
            scan_run_id=run_id,
            stock_quote_time=stock_ts,
            stock_quote_age_minutes=stock_age,
        )
        _append_jsonl(signal_path, signal)
        summary["counts"]["signals"] += 1

        symbol_report: dict[str, Any] = {
            "symbol": sym,
            "compliance_status": signal.get("compliance_status"),
            "signal": signal.get("signal"),
            "contract_passed": False,
            "recommendation": False,
        }

        skip_reason: Optional[str] = None
        if not allow_new_recs:
            skip_reason = "outside_recommendation_window"
        elif stock_age is not None and float(stock_age) > MAX_STOCK_QUOTE_AGE_MINUTES:
            skip_reason = "stock_quote_stale"
        else:
            skip_reason = skip_new_recommendation_reason(
                symbol=sym,
                signal=signal.get("signal"),
                open_symbols=open_symbols,
            )

        if skip_reason:
            symbol_report["skip_new_recommendation"] = skip_reason
            # Append-only skip marker (Stage1 signal already written above).
            _append_jsonl(
                signal_path,
                {
                    "signal_id": signal["signal_id"],
                    "symbol": sym,
                    "scan_run_id": run_id,
                    "event": "skip_new_recommendation",
                    "reason": skip_reason,
                    "stock_quote_age_minutes": stock_age,
                },
            )
            summary["counts"]["skipped_new_rec"] += 1
            summary["symbols"].append(symbol_report)
            continue

        candidates: list[dict[str, Any]] = []
        if fetch_market and signal.get("compliance_status") == "pass" and signal.get(
            "signal"
        ) in ("long", "short"):
            try:
                candidates = fetch_option_candidates(
                    sym,
                    underlying_price=spot if spot is not None else signal.get("spot"),
                    now=when,
                )
            except Exception as exc:
                logger.warning("option fetch failed %s: %s", sym, exc)
                candidates = []

        # Extra candidate fields (option last-trade / NaN→None) ignored by Stage2 gates
        # except via cleaned volume/OI.
        stage2 = select_contract(signal, candidates)
        stage2_dict = stage2.to_dict()
        if stock_timing is not None:
            stage2_dict.update(stock_timing.as_dict())
        if stage2.passed and stage2.contract is not None:
            stage2_dict.update(
                option_timing_from_candidates(
                    candidates, stage2.contract.option_symbol
                )
            )
        stage2_dict["scan_run_id"] = run_id
        _append_jsonl(contract_path, stage2_dict)
        if stage2.passed:
            summary["counts"]["contracts_passed"] += 1
            symbol_report["contract_passed"] = True

        if stage2.passed:
            try:
                rec = build_recommendation(signal, stage2)
            except RecommendationError as exc:
                logger.info("no recommendation for %s: %s", sym, exc)
                symbol_report["recommendation_error"] = str(exc)
                summary["symbols"].append(symbol_report)
                continue

            opt_timing = option_timing_from_candidates(
                candidates, rec.option_symbol
            )
            rec_dict = rec.to_dict()
            if stock_timing is not None:
                rec_dict.update(stock_timing.as_dict())
            rec_dict.update(opt_timing)
            rec_dict["scan_run_id"] = run_id
            if not trading_is_active():
                rec_dict["trading_active"] = False
                rec_dict["inactive_reason"] = stage3_inactive_reason()
            _append_jsonl(recommendation_path, rec_dict)
            summary["counts"]["recommendations"] += 1
            symbol_report["recommendation"] = True
            open_symbols.add(sym)

            row = log_recommendation(
                str(tracking_path),
                signal_id=rec.signal_id,
                signal_time=rec.signal_time,
                spot=signal.get("spot"),
                bid=rec.bid,
                ask=rec.ask,
                premium_quality="market",
                logged_at=when.isoformat(timespec="seconds"),
                trading_active=False if not trading_is_active() else bool(rec.trading_active),
                inactive_reason=(
                    stage3_inactive_reason()
                    if not trading_is_active()
                    else rec.inactive_reason
                ),
                stock_quote_time=(
                    stock_timing.quote_time.isoformat(timespec="seconds")
                    if stock_timing is not None
                    else None
                ),
                stock_quote_age_minutes=(
                    stock_timing.age_minutes if stock_timing is not None else None
                ),
                option_last_trade_time=opt_timing.get("option_last_trade_time"),
                option_last_trade_age_minutes=opt_timing.get(
                    "option_last_trade_age_minutes"
                ),
                option_last_trade_missing_reason=opt_timing.get(
                    "option_last_trade_missing_reason"
                ),
            )
            if row:
                summary["counts"]["tracking"] += 1

        summary["symbols"].append(symbol_report)

    return summary


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run experimental stage pipeline")
    parser.add_argument(
        "--tickers",
        default=",".join(DEFAULT_UNIVERSE),
        help="Comma-separated tickers (default: locked 12-name universe)",
    )
    parser.add_argument("--delay", type=float, default=0.30)
    parser.add_argument("--dry-run-spus", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    summary = run_pipeline(tickers=tickers, delay_between=args.delay)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
