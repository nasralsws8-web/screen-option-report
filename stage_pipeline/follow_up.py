"""Stage4 follow-up for open recommendations — bar-based levels; observe; close."""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, time
from pathlib import Path
from typing import Any, Optional, Sequence
from zoneinfo import ZoneInfo

from tracking.log import load_rows, update_outcome

from stage_pipeline.nyse_calendar import (
    EXIT_BID_DELAY_THRESHOLD_MINUTES,
    expiry_close_after,
)
from stage_pipeline.yahoo_fetch import fetch_intraday_bars, fetch_option_bid_ask

MARKET_TZ = ZoneInfo("America/New_York")
logger = logging.getLogger("stage_pipeline.follow_up")

OPEN = "open"
# Fallback when calendar has no close for the day (should not fire on trading days).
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


def _ensure_aware(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        return ts.replace(tzinfo=MARKET_TZ)
    return ts


def _parse_aware(raw: Any) -> Optional[datetime]:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        return _ensure_aware(datetime.fromisoformat(text.replace("Z", "+00:00")))
    except ValueError:
        return None


def _floor_minute(ts: datetime) -> datetime:
    aware = _ensure_aware(ts)
    return aware.replace(second=0, microsecond=0)


def bars_since(
    bars: Sequence[Any],
    *,
    since: Optional[datetime],
    until: datetime,
    inclusive_start: bool = False,
) -> list:
    """Bars in (since, until] by default; [since, until] when inclusive_start."""
    end = _ensure_aware(until)
    start = _ensure_aware(since) if since is not None else None
    out = []
    for b in bars:
        ts = _ensure_aware(b.ts)
        if start is not None:
            if inclusive_start:
                if ts < start:
                    continue
            elif ts <= start:
                continue
        if ts > end:
            continue
        out.append(b)
    out.sort(key=lambda x: x.ts)
    return out


def follow_up_scan_cursor(
    tracking_row: dict[str, Any],
    rec: dict[str, Any],
) -> tuple[Optional[datetime], bool]:
    """Return (cursor_ts, inclusive_start) for the next bar scan.

    Prefer ``last_bar_scanned_ts`` (exclusive). First follow-up uses the
    signal-minute bar itself (inclusive floor of signal/rec time).
    """
    parsed = _parse_aware(tracking_row.get("last_bar_scanned_ts"))
    if parsed is not None:
        return parsed, False

    for obs in reversed(list(tracking_row.get("observations") or [])):
        parsed = _parse_aware(obs.get("last_bar_scanned_ts"))
        if parsed is not None:
            return parsed, False

    for raw in (
        rec.get("signal_time"),
        tracking_row.get("signal_time"),
        tracking_row.get("logged_at"),
    ):
        parsed = _parse_aware(raw)
        if parsed is not None:
            return _floor_minute(parsed), True
    return None, True


# Back-compat name used by older call sites / tests.
def follow_up_since_ts(tracking_row: dict[str, Any], rec: dict[str, Any]) -> Optional[datetime]:
    cursor, _inclusive = follow_up_scan_cursor(tracking_row, rec)
    return cursor


def compute_max_r_reached(
    *,
    side: str,
    bars: Sequence[Any],
    targets: Sequence[Any],
    through_ts: Optional[datetime] = None,
    skip_targets_on_through_bar: bool = False,
) -> int:
    """Highest R target touched by highs (long) or lows (short): 0–3.

    When ``through_ts`` is set, only bars at or before that stamp count.
    When ``skip_targets_on_through_bar`` (loss close), the close bar itself
    does not contribute any target hits.
    """
    side_l = (side or "").lower()
    levels: list[Optional[float]] = []
    for i in range(3):
        if i < len(targets) and targets[i] is not None and targets[i] != "":
            try:
                levels.append(float(targets[i]))
            except (TypeError, ValueError):
                levels.append(None)
        else:
            levels.append(None)

    limit = _ensure_aware(through_ts) if through_ts is not None else None
    best = 0
    for bar in bars:
        ts = _ensure_aware(bar.ts)
        if limit is not None and ts > limit:
            continue
        if (
            skip_targets_on_through_bar
            and limit is not None
            and ts == limit
        ):
            continue
        high = float(bar.high)
        low = float(bar.low)
        if side_l == "long":
            for r, level in enumerate(levels, start=1):
                if level is not None and high >= level:
                    best = max(best, r)
        elif side_l == "short":
            for r, level in enumerate(levels, start=1):
                if level is not None and low <= level:
                    best = max(best, r)
    return int(best)


def decide_close_from_bars(
    *,
    side: str,
    bars: Sequence[Any],
    stop_loss: Optional[float],
    target_3r: Optional[float],
    expiry: Optional[date],
    now: datetime,
) -> tuple[Optional[str], Optional[str], Optional[datetime]]:
    """
    Walk bars in time order. Return (outcome, close_reason, hit_bar_ts).

    Long: low <= stop → loss; high >= 3R → win.
    Short: inverse.
    Same bar hits both stop and 3R → loss.
    Expiry-day last run still closes as expired when no earlier level hit.
    """
    now_ny = _ensure_aware(now).astimezone(MARKET_TZ)
    side_l = (side or "").lower()
    stop = float(stop_loss) if stop_loss is not None else None
    tp3 = float(target_3r) if target_3r is not None else None

    for bar in bars:
        high = float(bar.high)
        low = float(bar.low)
        ts = _ensure_aware(bar.ts)
        if side_l == "long":
            stop_hit = stop is not None and low <= stop
            target_hit = tp3 is not None and high >= tp3
            if stop_hit and target_hit:
                return "loss", "stock_stop", ts
            if stop_hit:
                return "loss", "stock_stop", ts
            if target_hit:
                return "win", "stock_target_3r", ts
        elif side_l == "short":
            stop_hit = stop is not None and high >= stop
            target_hit = tp3 is not None and low <= tp3
            if stop_hit and target_hit:
                return "loss", "stock_stop", ts
            if stop_hit:
                return "loss", "stock_stop", ts
            if target_hit:
                return "win", "stock_target_3r", ts

    threshold = expiry_close_after(now_ny.date()) or EXPIRY_CLOSE_AFTER
    if expiry is not None and now_ny.date() == expiry and now_ny.time() >= threshold:
        return "expired", "expiry_day_last_run", None
    return None, None, None


def compute_exit_bid_lag(
    *,
    bid_observed_at: datetime,
    level_hit_at: Optional[datetime],
) -> tuple[Optional[float], bool]:
    """Return (lag_minutes, exit_price_delayed) vs stock level-hit time."""
    if level_hit_at is None:
        return None, False
    lag = (
        _ensure_aware(bid_observed_at) - _ensure_aware(level_hit_at)
    ).total_seconds() / 60.0
    delayed = lag > EXIT_BID_DELAY_THRESHOLD_MINUTES
    return round(lag, 2), delayed


# Back-compat alias used by older tests — thin wrapper kept for imports.
def decide_close(
    *,
    side: str,
    spot: Optional[float],
    stop_loss: Optional[float],
    target_3r: Optional[float],
    expiry: Optional[date],
    now: datetime,
) -> tuple[Optional[str], Optional[str]]:
    """Deprecated spot-at-run helper; prefer decide_close_from_bars."""
    now_ny = _ensure_aware(now).astimezone(MARKET_TZ)
    threshold = expiry_close_after(now_ny.date()) or EXPIRY_CLOSE_AFTER
    if expiry is not None and now_ny.date() == expiry and now_ny.time() >= threshold:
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
    """For every open Stage4 row: scan bars since last obs; observe; maybe close."""
    import time as _time

    recs = latest_recommendations_by_signal_id(recommendation_path)
    open_rows = open_tracking_rows(tracking_path)
    summary = {"followed": 0, "closed": 0, "errors": 0, "details": []}
    now = _ensure_aware(now)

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
        targets = list(rec.get("targets") or [])
        target_3r = targets[2] if len(targets) >= 3 else None

        bars: list = []
        spot = None
        try:
            all_bars, _timing, spot = fetch_intraday_bars(sym, now=now)
            cursor, inclusive = follow_up_scan_cursor(row, rec)
            bars = bars_since(
                all_bars,
                since=cursor,
                until=now,
                inclusive_start=inclusive,
            )
        except Exception as exc:
            logger.warning("follow-up bars %s: %s", sym, exc)

        bid = None
        exit_bid_observed_at = None
        try:
            bid, _ask = fetch_option_bid_ask(sym, opt, expiry)
            if bid is not None:
                exit_bid_observed_at = now
        except Exception as exc:
            logger.warning("follow-up option %s: %s", opt, exc)

        outcome_hint, close_reason, hit_bar_ts = decide_close_from_bars(
            side=side,
            bars=bars,
            stop_loss=float(stop) if stop is not None else None,
            target_3r=float(target_3r) if target_3r is not None else None,
            expiry=_parse_expiry(expiry),
            now=now,
        )

        skip_close_targets = outcome_hint == "loss" and hit_bar_ts is not None
        window_max_r = compute_max_r_reached(
            side=side,
            bars=bars,
            targets=targets,
            through_ts=hit_bar_ts,
            skip_targets_on_through_bar=skip_close_targets,
        )
        prev_max = row.get("max_r_reached")
        try:
            prev_i = int(prev_max) if prev_max is not None else 0
        except (TypeError, ValueError):
            prev_i = 0
        max_r = max(prev_i, window_max_r)

        lag_minutes, exit_delayed = compute_exit_bid_lag(
            bid_observed_at=exit_bid_observed_at or now,
            level_hit_at=hit_bar_ts,
        )
        if bid is None:
            lag_minutes, exit_delayed = None, False

        last_scanned = None
        if bars:
            last_scanned = _ensure_aware(bars[-1].ts)
        elif row.get("last_bar_scanned_ts"):
            last_scanned = _parse_aware(row.get("last_bar_scanned_ts"))

        try:
            updated = update_outcome(
                str(tracking_path),
                sid,
                observed_at=now.isoformat(timespec="seconds"),
                outcome=outcome_hint if close_reason else OPEN,
                exit_bid=bid,
                exit_spot=spot,
                close_reason=close_reason,
                max_r_reached=max_r,
                level_hit_at=(
                    hit_bar_ts.astimezone(MARKET_TZ).isoformat(timespec="seconds")
                    if hit_bar_ts is not None
                    else None
                ),
                last_bar_scanned_ts=(
                    last_scanned.astimezone(MARKET_TZ).isoformat(timespec="seconds")
                    if last_scanned is not None
                    else None
                ),
                exit_bid_observed_at=(
                    exit_bid_observed_at.astimezone(MARKET_TZ).isoformat(
                        timespec="seconds"
                    )
                    if exit_bid_observed_at is not None
                    else None
                ),
                exit_bid_lag_minutes=lag_minutes,
                exit_price_delayed=exit_delayed if bid is not None else None,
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
                    "max_r_reached": max_r,
                    "level_hit_at": updated.get("level_hit_at"),
                    "last_bar_scanned_ts": updated.get("last_bar_scanned_ts"),
                    "exit_bid_lag_minutes": lag_minutes,
                    "exit_price_delayed": updated.get("exit_price_delayed"),
                    "bars_scanned": len(bars),
                }
            )
        except Exception as exc:
            summary["errors"] += 1
            summary["details"].append({"signal_id": sid, "error": str(exc)})
            logger.warning("follow-up update %s: %s", sid, exc)

    return summary
