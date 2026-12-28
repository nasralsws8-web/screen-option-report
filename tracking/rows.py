"""Build a Stage4TrackingRow. No mid-spread fill is stored."""

from datetime import datetime
from zoneinfo import ZoneInfo

from tracking.trust import assess_prices

MARKET_TZ = ZoneInfo("America/New_York")
CLOSED_OUTCOMES = ("win", "loss", "expired")
OPEN_OUTCOME = "open"
# Mirror recommendation.sharia.INACTIVE_REASON — keep local to avoid import cycles.
DEFAULT_INACTIVE_REASON = "pending_sharia_specialist_ruling"


def _stored_number(value):
    """Keep a real number for the audit trail. Drop blanks and non-numbers."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    return number


def require_aware(stamp):
    """ISO-8601 timestamp that carries a timezone offset."""
    text = str(stamp or "").strip()
    if not text:
        raise ValueError("timestamp is required")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"invalid timestamp: {stamp}") from exc
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include a timezone offset")
    return parsed


def _iso(moment):
    return moment.astimezone(MARKET_TZ).isoformat(timespec="seconds")


def option_return_pct(entry_ask, exit_bid):
    """Long-option return from buying the ask and selling a later bid.

    Returns None when either price is missing. Never uses the mid.
    """
    if entry_ask is None or exit_bid is None:
        return None
    entry = float(entry_ask)
    exit_px = float(exit_bid)
    if entry <= 0 or exit_px < 0:
        return None
    return (exit_px - entry) / entry * 100.0


def build_row(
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
    """Return a new open tracking row.

    Schema additions (no calculation change): ``trading_active``,
    ``inactive_reason``, and separate stock vs option Yahoo timestamps.
    While options are sharia-locked, callers must pass trading_active=False
    with inactive_reason from Stage 3.
    """
    if not str(signal_id or "").strip():
        raise ValueError("signal_id is required")
    aware_signal = require_aware(signal_time)
    if logged_at is None:
        logged = datetime.now(MARKET_TZ)
    else:
        logged = require_aware(logged_at)
    trusted, reason = assess_prices(
        spot=spot,
        bid=bid,
        ask=ask,
        premium_quality=premium_quality,
        quality_note=quality_note,
    )
    active = bool(trading_active)
    if inactive_reason is None:
        hold_reason = None if active else DEFAULT_INACTIVE_REASON
    else:
        hold_reason = str(inactive_reason)
    if not active and not hold_reason:
        raise ValueError("inactive tracking row requires inactive_reason")
    if active and hold_reason:
        raise ValueError("active tracking row cannot carry inactive_reason")

    row = {
        "signal_id": str(signal_id).strip(),
        "signal_time": _iso(aware_signal),
        "logged_at": _iso(logged),
        "prices_trusted": bool(trusted),
        "exclusion_reason": reason,
        "spot_at_signal": _stored_number(spot),
        "option_bid_at_signal": _stored_number(bid),
        "option_ask_at_signal": _stored_number(ask),
        "entry_reference": "ask",
        "outcome": OPEN_OUTCOME,
        "option_return_pct": None,
        "observations": [],
        "trading_active": active,
        "inactive_reason": hold_reason,
    }
    if stock_quote_time is not None:
        row["stock_quote_time"] = _iso(require_aware(stock_quote_time))
    if stock_quote_age_minutes is not None:
        row["stock_quote_age_minutes"] = round(float(stock_quote_age_minutes), 2)
    # Option last-trade: allow explicit None + reason (never invent wall-clock).
    if option_last_trade_time is not None:
        row["option_last_trade_time"] = _iso(require_aware(option_last_trade_time))
        row["option_last_trade_age_minutes"] = (
            None
            if option_last_trade_age_minutes is None
            else round(float(option_last_trade_age_minutes), 2)
        )
        row["option_last_trade_missing_reason"] = None
    else:
        row["option_last_trade_time"] = None
        row["option_last_trade_age_minutes"] = None
        if option_last_trade_missing_reason is not None:
            row["option_last_trade_missing_reason"] = str(
                option_last_trade_missing_reason
            )
    return row


def apply_observation(
    row,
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
    """Append a follow-up. Entry prices on the row are not rewritten.

    When exit_bid is present and the signal quote was trusted, the return
    is ask-at-signal versus that later bid. A positive return is a win,
    otherwise a loss, unless the caller marks the contract expired.

    Stock-level ``outcome`` / ``max_r_reached`` are the primary result.
    ``option_return_pct`` is approximate when the bid was taken after the
    level hit (see ``exit_price_delayed``). Metadata fields do not change
    return math.
    """
    observed = require_aware(observed_at)
    entry_ask = row.get("option_ask_at_signal")
    ret = None
    if row.get("prices_trusted") and exit_bid is not None:
        ret = option_return_pct(entry_ask, exit_bid)

    label = str(outcome or "").strip().lower() or None
    # Explicit open stays open (follow-up can still record bid/spot on the
    # observation). Win/loss math from exit_bid is unchanged when closing.
    if label == "expired":
        final = "expired"
    elif label == OPEN_OUTCOME:
        final = OPEN_OUTCOME
    elif label in CLOSED_OUTCOMES:
        final = label
    elif ret is not None:
        final = "win" if ret > 0 else "loss"
    else:
        final = row.get("outcome") or OPEN_OUTCOME

    observation = {
        "observed_at": _iso(observed),
        "outcome": final,
        "exit_bid": None if exit_bid is None else float(exit_bid),
        "exit_spot": None if exit_spot is None else float(exit_spot),
        "option_return_pct": ret,
    }
    if close_reason is not None:
        observation["close_reason"] = str(close_reason)
    if max_r_reached is not None:
        observation["max_r_reached"] = int(max_r_reached)
    if level_hit_at is not None:
        observation["level_hit_at"] = _iso(require_aware(level_hit_at))
    if last_bar_scanned_ts is not None:
        observation["last_bar_scanned_ts"] = _iso(require_aware(last_bar_scanned_ts))
    if exit_bid_observed_at is not None:
        observation["exit_bid_observed_at"] = _iso(
            require_aware(exit_bid_observed_at)
        )
    if exit_bid_lag_minutes is not None:
        observation["exit_bid_lag_minutes"] = float(exit_bid_lag_minutes)
    if exit_price_delayed is not None:
        observation["exit_price_delayed"] = bool(exit_price_delayed)
    history = list(row.get("observations") or [])
    history.append(observation)
    updated = dict(row)
    updated["observations"] = history
    updated["outcome"] = final
    if final == OPEN_OUTCOME:
        # Keep row-level return unset while still open; observation carries snapshot.
        updated["option_return_pct"] = None
    else:
        updated["option_return_pct"] = (
            ret if ret is not None else row.get("option_return_pct")
        )
    if max_r_reached is not None:
        updated["max_r_reached"] = int(max_r_reached)
    if last_bar_scanned_ts is not None:
        updated["last_bar_scanned_ts"] = _iso(require_aware(last_bar_scanned_ts))
    if exit_bid_observed_at is not None:
        updated["exit_bid_observed_at"] = _iso(require_aware(exit_bid_observed_at))
    if exit_bid_lag_minutes is not None:
        updated["exit_bid_lag_minutes"] = float(exit_bid_lag_minutes)
    if exit_price_delayed is not None:
        updated["exit_price_delayed"] = bool(exit_price_delayed)
    if final != OPEN_OUTCOME and exit_bid is None:
        # Closed without an exit bid: do not carry the previous open
        # observation's bid timing, or the row looks like a timely exit.
        updated.pop("exit_bid_observed_at", None)
        updated.pop("exit_bid_lag_minutes", None)
        updated["exit_price_delayed"] = None
    if close_reason is not None and final != OPEN_OUTCOME:
        updated["close_reason"] = str(close_reason)
        if level_hit_at is not None:
            updated["level_hit_at"] = _iso(require_aware(level_hit_at))
            updated["closed_at"] = _iso(require_aware(level_hit_at))
        else:
            updated["closed_at"] = _iso(observed)
    return updated
