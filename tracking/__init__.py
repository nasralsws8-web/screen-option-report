"""Stage 4 tracking: log recommendations and follow outcomes.

Entry cost is the ask at signal time. Exit value is a later bid.
The mid of bid and ask is never treated as a fill.
Rows with estimated or untrusted quotes are stored and marked, then
left out of performance.
"""

from tracking.log import load_rows, log_recommendation, update_outcome
from tracking.open_recs import open_recommendation_symbols
from tracking.performance import performance_report
from tracking.trust import assess_prices

__all__ = [
    "assess_prices",
    "load_rows",
    "log_recommendation",
    "open_recommendation_symbols",
    "performance_report",
    "update_outcome",
]
