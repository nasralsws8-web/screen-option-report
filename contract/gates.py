"""Hard pass/fail gates for Stage 2 contract selection.

Order (first failure wins; no compensatory scoring):
  1. spread
  2. liquidity
  3. premium / price
  4. expiry

TEMPORARY / TUNABLE thresholds live on ``GateLimits`` defaults in models.py.
Keep current numbers until Stage 4 tracking data arrives; then retune from
outcomes. Gate *logic* (hard fail, no compensatory scoring) stays fixed.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

from .models import GateLimits, OptionCandidate

ET = ZoneInfo("America/New_York")

# Canonical fail_reason strings (snake_case).
FAIL_INVALID_QUOTE = "invalid_quote"
FAIL_SPREAD_TOO_WIDE = "spread_too_wide"
FAIL_LIQUIDITY_TOO_LOW = "liquidity_too_low"
FAIL_PREMIUM_TOO_LOW = "premium_too_low"
FAIL_PREMIUM_TOO_HIGH = "premium_too_high"
FAIL_PREMIUM_PRICE_RATIO = "premium_price_ratio_too_high"
FAIL_UNDERLYING_PRICE = "underlying_price_invalid"
FAIL_EXPIRY_INVALID = "expiry_invalid"
FAIL_EXPIRY_TOO_NEAR = "expiry_too_near"
FAIL_EXPIRY_TOO_FAR = "expiry_too_far"
FAIL_ZERO_DTE = "zero_dte_rejected"

# Signal-level rejects (before candidate gates).
FAIL_SIGNAL_NOT_ACTIONABLE = "signal_not_actionable"
FAIL_COMPLIANCE_NOT_PASS = "compliance_not_pass"
FAIL_NO_CANDIDATES = "no_candidates"
FAIL_RIGHT_MISMATCH = "right_mismatch"
FAIL_SYMBOL_MISMATCH = "symbol_mismatch"


def parse_asof_date(signal_time: str) -> date:
    """Parse ISO-8601 signal_time to a calendar date in America/New_York."""
    raw = signal_time.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ET)
    return dt.astimezone(ET).date()


def parse_expiry(expiry: str) -> date:
    return date.fromisoformat(str(expiry).strip()[:10])


def days_to_expiry(expiry: str, asof: date) -> int:
    return (parse_expiry(expiry) - asof).days


def spread_pct(bid: float, ask: float) -> Optional[float]:
    """(ask − bid) / ask. None when quote is unusable."""
    if ask is None or bid is None:
        return None
    ask_f = float(ask)
    bid_f = float(bid)
    if ask_f <= 0 or bid_f < 0 or ask_f < bid_f:
        return None
    return (ask_f - bid_f) / ask_f


def effective_liquidity(open_interest: Optional[float], volume: Optional[float]) -> float:
    """Prefer open interest; if OI is 0/missing, fall back to contract volume."""
    oi = float(open_interest) if open_interest is not None else 0.0
    vol = float(volume) if volume is not None else 0.0
    if oi > 0:
        return oi
    return vol


def check_spread(
    candidate: OptionCandidate, limits: GateLimits
) -> Optional[str]:
    sp = spread_pct(candidate.bid, candidate.ask)
    if sp is None:
        return FAIL_INVALID_QUOTE
    if sp > limits.max_spread_pct:
        return FAIL_SPREAD_TOO_WIDE
    return None


def check_liquidity(
    candidate: OptionCandidate, limits: GateLimits
) -> Optional[str]:
    liq = effective_liquidity(candidate.open_interest, candidate.volume)
    if liq < limits.min_open_interest:
        return FAIL_LIQUIDITY_TOO_LOW
    return None


def check_premium_price(
    candidate: OptionCandidate, limits: GateLimits
) -> Optional[str]:
    """Premium dollar band + optional premium/underlying-price ratio."""
    prem = candidate.premium
    if prem < limits.prem_min:
        return FAIL_PREMIUM_TOO_LOW
    if prem > limits.prem_max:
        return FAIL_PREMIUM_TOO_HIGH

    px = candidate.underlying_price
    if px is not None:
        if px <= 0 or px > limits.max_stock_price:
            return FAIL_UNDERLYING_PRICE
        if (prem / px) > limits.max_premium_to_price:
            return FAIL_PREMIUM_PRICE_RATIO
    return None


def check_expiry(
    candidate: OptionCandidate,
    limits: GateLimits,
    asof: date,
) -> Optional[str]:
    try:
        dte = days_to_expiry(candidate.expiry, asof)
    except ValueError:
        return FAIL_EXPIRY_INVALID
    if dte < 0:
        return FAIL_EXPIRY_INVALID
    if dte == 0:
        if limits.allow_zero_dte:
            return None
        return FAIL_ZERO_DTE
    if dte < limits.min_dte:
        return FAIL_EXPIRY_TOO_NEAR
    if dte > limits.max_dte:
        return FAIL_EXPIRY_TOO_FAR
    return None


def evaluate_candidate(
    candidate: OptionCandidate,
    limits: GateLimits,
    asof: date,
) -> Tuple[bool, Optional[str]]:
    """Run hard gates in fixed order. First failure reason wins."""
    for checker in (
        lambda: check_spread(candidate, limits),
        lambda: check_liquidity(candidate, limits),
        lambda: check_premium_price(candidate, limits),
        lambda: check_expiry(candidate, limits, asof),
    ):
        reason = checker()
        if reason is not None:
            return False, reason
    return True, None
