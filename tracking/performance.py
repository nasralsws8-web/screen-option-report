"""Performance on trusted, closed rows only.

Primary result is the stock-level ``outcome`` plus ``max_r_reached``.
``option_return_pct`` is approximate (bid often recorded after the stock
level hit); see ``exit_price_delayed``.

Untrusted rows stay in the log with exclusion_reason and are counted
apart from the medians.
"""

import statistics

from tracking.log import load_rows
from tracking.rows import CLOSED_OUTCOMES


def _median(values):
    if not values:
        return None
    return statistics.median(values)


def performance_report(path):
    rows = load_rows(path)
    return summarize(rows)


def summarize(rows):
    excluded = {}
    trusted_open = 0
    trusted_closed = []
    closed_without_return = 0

    for row in rows:
        if not row.get("prices_trusted"):
            reason = row.get("exclusion_reason") or "unspecified"
            excluded[reason] = excluded.get(reason, 0) + 1
            continue
        outcome = str(row.get("outcome") or "")
        if outcome not in CLOSED_OUTCOMES:
            trusted_open += 1
            continue
        trusted_closed.append(row)
        if row.get("option_return_pct") is None:
            closed_without_return += 1

    wins = sum(1 for row in trusted_closed if str(row.get("outcome")) == "win")
    losses = sum(1 for row in trusted_closed if str(row.get("outcome")) == "loss")
    expired = sum(1 for row in trusted_closed if str(row.get("outcome")) == "expired")
    # Legacy alias: option-return sign (approximate).
    returns = [
        float(row["option_return_pct"])
        for row in trusted_closed
        if row.get("option_return_pct") is not None
    ]
    max_rs = []
    for row in trusted_closed:
        raw = row.get("max_r_reached")
        if raw is None:
            continue
        try:
            max_rs.append(int(raw))
        except (TypeError, ValueError):
            continue
    delayed = sum(1 for row in trusted_closed if row.get("exit_price_delayed") is True)

    return {
        "rows": len(rows),
        "trusted_closed": len(trusted_closed),
        "trusted_closed_with_return": len(returns),
        "trusted_open": trusted_open,
        "closed_without_exit_bid": closed_without_return,
        "wins": wins,
        "losses": losses,
        "expired": expired,
        # Back-compat key used by older tests (stock losses + expired).
        "losses_or_flat": losses + expired,
        "median_max_r_reached": _median(max_rs),
        "median_option_return_pct": _median(returns),
        "option_return_is_approximate": True,
        "exit_price_delayed_count": delayed,
        "excluded_by_reason": excluded,
        "excluded_rows": sum(excluded.values()),
    }
