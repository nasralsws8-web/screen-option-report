"""Performance on trusted, closed rows only.

Untrusted rows stay in the log with exclusion_reason and are counted
apart from the return median. The median is the headline figure because
a few bad marks in the unsupervised month pulled the mean far from the
typical contract.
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
        ret = row.get("option_return_pct")
        if ret is None:
            closed_without_return += 1
            continue
        trusted_closed.append(row)

    returns = [float(row["option_return_pct"]) for row in trusted_closed]
    wins = sum(1 for value in returns if value > 0)
    losses = sum(1 for value in returns if value <= 0)
    return {
        "rows": len(rows),
        "trusted_closed_with_return": len(trusted_closed),
        "trusted_open": trusted_open,
        "closed_without_exit_bid": closed_without_return,
        "wins": wins,
        "losses_or_flat": losses,
        "median_option_return_pct": _median(returns),
        "excluded_by_reason": excluded,
        "excluded_rows": sum(excluded.values()),
    }
