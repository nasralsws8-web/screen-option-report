"""Append-only JSONL log of Stage4TrackingRow records.

The first write for a signal_id freezes prices at signal time.
Later calls do not replace those prices.
"""

import json
import os

from tracking.rows import apply_observation, build_row


def load_rows(path):
    if not path or not os.path.exists(path):
        return []
    rows = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            rows.append(json.loads(text))
    return rows


def _write_rows(path, rows):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
            handle.write("\n")


def log_recommendation(
    path,
    *,
    signal_id,
    signal_time,
    spot,
    bid,
    ask,
    premium_quality=None,
    quality_note=None,
    logged_at=None,
    trading_active=False,
    inactive_reason=None,
    stock_quote_time=None,
    stock_quote_age_minutes=None,
    option_last_trade_time=None,
    option_last_trade_age_minutes=None,
    option_last_trade_missing_reason=None,
):
    """Insert one open row. If signal_id already exists, return it unchanged.

    Logs every recommendation including sharia-inactive ones
    (``trading_active=False`` + ``inactive_reason``).
    Stock and option Yahoo timestamps are separate fields.
    """
    rows = load_rows(path)
    for existing in rows:
        if existing.get("signal_id") == str(signal_id).strip():
            return existing
    row = build_row(
        signal_id=signal_id,
        signal_time=signal_time,
        spot=spot,
        bid=bid,
        ask=ask,
        premium_quality=premium_quality,
        quality_note=quality_note,
        logged_at=logged_at,
        trading_active=trading_active,
        inactive_reason=inactive_reason,
        stock_quote_time=stock_quote_time,
        stock_quote_age_minutes=stock_quote_age_minutes,
        option_last_trade_time=option_last_trade_time,
        option_last_trade_age_minutes=option_last_trade_age_minutes,
        option_last_trade_missing_reason=option_last_trade_missing_reason,
    )
    rows.append(row)
    _write_rows(path, rows)
    return row


def update_outcome(
    path,
    signal_id,
    *,
    observed_at,
    outcome=None,
    exit_bid=None,
    exit_spot=None,
    close_reason=None,
    max_r_reached=None,
    level_hit_at=None,
    last_bar_scanned_ts=None,
    exit_bid_observed_at=None,
    exit_bid_lag_minutes=None,
    exit_price_delayed=None,
):
    """Record a later observation. Raises KeyError if the signal was never logged."""
    rows = load_rows(path)
    found = None
    for index, row in enumerate(rows):
        if row.get("signal_id") == str(signal_id).strip():
            found = index
            break
    if found is None:
        raise KeyError(signal_id)
    updated = apply_observation(
        rows[found],
        observed_at=observed_at,
        outcome=outcome,
        exit_bid=exit_bid,
        exit_spot=exit_spot,
        close_reason=close_reason,
        max_r_reached=max_r_reached,
        level_hit_at=level_hit_at,
        last_bar_scanned_ts=last_bar_scanned_ts,
        exit_bid_observed_at=exit_bid_observed_at,
        exit_bid_lag_minutes=exit_bid_lag_minutes,
        exit_price_delayed=exit_price_delayed,
    )
    rows[found] = updated
    _write_rows(path, rows)
    return updated
