"""Skip a new Stage 3 recommendation when the symbol already has an open one.

An open long or short on the same symbol is enough. The opposite signal does
not close or rewrite the existing recommendation.
"""

from __future__ import annotations

from typing import Optional

SKIP_OPEN_POSITION_SAME_SYMBOL = "open_position_same_symbol"


def skip_new_recommendation_reason(
    *,
    symbol: str,
    signal: Optional[str],
    open_symbols: set[str],
) -> Optional[str]:
    """Return the skip reason, or None when a new recommendation may be built."""
    side = str(signal or "").lower()
    if side not in ("long", "short"):
        return None
    if str(symbol or "").upper().strip() in open_symbols:
        return SKIP_OPEN_POSITION_SAME_SYMBOL
    return None
