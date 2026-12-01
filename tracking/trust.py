"""Decide whether prices at signal time can enter performance.

The unsupervised month showed two failure modes this module refuses:
a last-sale print with an empty bid/ask, and a mark the screener already
labeled estimate or unreliable. A real bid and ask stay as two prices.
Their average is not a fill.
"""

EXCLUSION_MISSING_SPOT = "missing_spot"
EXCLUSION_MISSING_QUOTE = "missing_bid_ask"
EXCLUSION_NON_POSITIVE = "non_positive_quote"
EXCLUSION_CROSSED = "crossed_market"
EXCLUSION_ESTIMATED = "estimated_quote"
EXCLUSION_UNTRUSTED = "untrusted_mark"


def _num(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number


def _note(quality_note):
    return str(quality_note or "")


def assess_prices(*, spot, bid, ask, premium_quality=None, quality_note=None):
    """Return (prices_trusted, exclusion_reason).

    exclusion_reason is None only when prices_trusted is True.
    """
    quality = str(premium_quality or "").strip().lower()
    note = _note(quality_note)
    note_l = note.lower()

    if quality == "unreliable" or "unreliable" in note_l or "لا تعتمد" in note:
        return False, EXCLUSION_UNTRUSTED
    if (
        quality == "estimate"
        or "تقدير" in note
        or "bid/ask صفر" in note_l
        or "bid/ask zero" in note_l
    ):
        return False, EXCLUSION_ESTIMATED

    spot_n = _num(spot)
    bid_n = _num(bid)
    ask_n = _num(ask)

    if spot_n is None:
        return False, EXCLUSION_MISSING_SPOT
    if spot_n <= 0:
        return False, EXCLUSION_NON_POSITIVE
    if bid_n is None or ask_n is None:
        return False, EXCLUSION_MISSING_QUOTE
    if bid_n <= 0 or ask_n <= 0:
        return False, EXCLUSION_NON_POSITIVE
    if ask_n < bid_n:
        return False, EXCLUSION_CROSSED
    return True, None
