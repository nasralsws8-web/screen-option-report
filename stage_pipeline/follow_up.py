"""Stage4 follow-up for open recommendations — observe prices; close on levels/expiry."""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, time
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

from tracking.log import load_rows, update_outcome

from stage_pipeline.yahoo_fetch import fetch_intraday_bars, fetch_option_bid_ask

MARKET_TZ = ZoneInfo("America/New_York")
logger = logging.getLogger("stage_pipeline.follow_up")

OPEN = "open"
EXPIRY_CLOSE_AFTER = time(15, 45)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path or not Path(path).exists():
        return []
    rows = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            rows.append(json.loads(text))
    return rows


def latest_recommendations_by_signal_id(path: Path) -> dict[str, dict[str, Any]]:
    """Last recommendation row wins per signal_id."""
    out: dict[str, dict[str, Any]] = {}
    for row in load_jsonl(path):
        sid = str(row.get("signal_id") or "").strip()
        if sid:
            out[sid] = row
    return out


def open_tracking_rows(path: Path) -> list[dict[str, Any]]:
    return [r for r in load_rows(str(path)) if str(r.get("outcome") or "") == OPEN]


def open_keys_by_symbol_direction(
    tracking_path: Path,
    recommendation_path: Path,
) -> set[tuple[str, str]]:
    """Set of (SYMBOL, long|short) that already have an open Stage4 row."""
    recs = latest_recommendations_by_signal_id(recommendation_path)
    keys: set[tuple[str, str]] = set()
    for row in open_tracking_rows(tracking_path):
        sid = str(row.get("signal_id") or "")
        rec = recs.get(sid) or {}
        sym = str(rec.get("symbol") or sid.split(":", 1)[0]).upper()
        direction = str(rec.get("signal") or "").lower()
        if sym and direction in ("long", "short"):
            keys.add((sym, direction))
    return keys


def _parse_expiry(raw: Any) -> Optional[date]:
    text = str(raw or "").strip()[:10]
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def decide_close(
    *,
    side: str,
    spot: Optional[float],
    stop_loss: Optional[float],
    target_3r: Optional[float],
    expiry: Optional[date],
    now: datetime,
) -> tuple[Optional[str], Optional[str]]:
    """
    Return (outcome_hint, close_reason) or (None, None) to stay open.

    outcome_hint is passed to update_outcome; return math still uses exit_bid.
    """
    now_ny = now.astimezone(MARKET_TZ) if now.tzinfo else now.replace(tzinfo=MARKET_TZ)
    if expiry is not None and now_ny.date() == expiry and now_ny.time() >= EXPIRY_CLOSE_AFTER:
        return "expired", "expiry_day_last_run"

    if spot is None:
        return None, None
    side_l = (side or "").lower()
    if side_l == "long":
        if stop_loss is not None and spot <= float(stop_loss):
            return "loss", "stock_stop"
        if target_3r is not None and spot >= float(target_3r):
            return "win", "stock_target_3r"
    elif side_l == "short":
        if stop_loss is not None and spot >= float(stop_loss):
            return "loss", "stock_stop"
        if target_3r is not None and spot <= float(target_3r):
            return "win", "stock_target_3r"
    return None, None


def follow_up_open_recommendations(
    *,
    tracking_path: Path,
    recommendation_path: Path,
    now: datetime,
    delay_between: float = 0.0,
) -> dict[str, Any]:
    """For every open Stage4 row: fetch spot + option bid; observe; maybe close."""
    import time as _time

    recs = latest_recommendations_by_signal_id(recommendation_path)
    open_rows = open_tracking_rows(tracking_path)
    summary = {"followed": 0, "closed": 0, "errors": 0, "details": []}

    for i, row in enumerate(open_rows):
        if i and delay_between > 0:
            _time.sleep(delay_between)
        sid = str(row.get("signal_id") or "")
        rec = recs.get(sid)
        if not rec:
            summary["details"].append({"signal_id": sid, "skip": "no_recommendation"})
            continue
        sym = str(rec.get("symbol") or "").upper()
        opt = str(rec.get("option_symbol") or "")
        expiry = str(rec.get("expiry") or "")[:10]
        side = str(rec.get("signal") or "")
        stop = rec.get("stop_loss")
        targets = rec.get("targets") or []
        target_3r = targets[2] if len(targets) >= 3 else None

        spot = None
        try:
            _bars, _timing, spot = fetch_intraday_bars(sym, now=now)
        except Exception as exc:
            logger.warning("follow-up bars %s: %s", sym, exc)

        bid = None
        try:
            bid, _ask = fetch_option_bid_ask(sym, opt, expiry)
        except Exception as exc:
            logger.warning("follow-up option %s: %s", opt, exc)

        outcome_hint, close_reason = decide_close(
            side=side,
            spot=spot,
            stop_loss=float(stop) if stop is not None else None,
            target_3r=float(target_3r) if target_3r is not None else None,
            expiry=_parse_expiry(expiry),
            now=now,
        )

        try:
            updated = update_outcome(
                str(tracking_path),
                sid,
                observed_at=now.isoformat(timespec="seconds"),
                outcome=outcome_hint if close_reason else OPEN,
                exit_bid=bid,
                exit_spot=spot,
                close_reason=close_reason,
            )
            summary["followed"] += 1
            if updated.get("outcome") != OPEN:
                summary["closed"] += 1
            summary["details"].append(
                {
                    "signal_id": sid,
                    "spot": spot,
                    "exit_bid": bid,
                    "outcome": updated.get("outcome"),
                    "close_reason": close_reason,
                }
            )
        except Exception as exc:
            summary["errors"] += 1
            summary["details"].append({"signal_id": sid, "error": str(exc)})
            logger.warning("follow-up update %s: %s", sid, exc)

    return summary
