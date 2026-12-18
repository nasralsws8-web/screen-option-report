"""Grade helpers for Stage 3.

``final_grade`` = weaker of signal strength and contract quality (A > B > C > D).
No compensatory scoring: a strong signal cannot lift a weak contract, and a
strong contract cannot lift a weak signal.

``contract_quality`` for a Stage-2-passed contract is A–C only (never D).
Thresholds come from Stage 2 ``GateLimits`` (prem_min/max, max_spread_pct,
min_open_interest) — no hardcoded 2.0 / 1000 / 7.5% bands.
"""

from __future__ import annotations

from typing import Iterable, Optional, Sequence

from contract.gates import effective_liquidity, spread_pct
from contract.models import GateLimits, Stage2Contract

GRADE_ORDER = ("A", "B", "C", "D")
CONTRACT_QUALITY_GRADES = ("A", "B", "C")  # passed contracts only
GRADE_RANK = {g: i for i, g in enumerate(GRADE_ORDER)}  # A=0 … D=3 (lower is stronger)


def weaker_grade(*grades: str) -> str:
    """Return the weakest grade among A–D inputs (no averaging)."""
    cleaned: list[str] = []
    for g in grades:
        if g is None:
            raise ValueError("grade is required")
        text = str(g).strip().upper()
        if text not in GRADE_RANK:
            raise ValueError(f"invalid grade: {g}")
        cleaned.append(text)
    if not cleaned:
        raise ValueError("at least one grade is required")
    return max(cleaned, key=lambda g: GRADE_RANK[g])


def _tertile_from_top(value: float, ceiling: float) -> str:
    """Map ``value`` in [0, ceiling] to A/B/C (best when closer to 0).

    A: <= ceiling/3, B: <= 2*ceiling/3, C: otherwise (still within ceiling).
    """
    if ceiling <= 0:
        return "C"
    if value <= ceiling / 3.0:
        return "A"
    if value <= 2.0 * ceiling / 3.0:
        return "B"
    return "C"


def _tertile_from_floor(value: float, floor: float) -> str:
    """Map ``value`` >= floor to A/B/C (best when farther above floor).

    A: >= 4*floor, B: >= 2*floor, C: >= floor (Stage 2 pass band).
    """
    if floor <= 0:
        return "C"
    if value >= 4.0 * floor:
        return "A"
    if value >= 2.0 * floor:
        return "B"
    return "C"


def _spread_quality(contract: Stage2Contract, limits: GateLimits) -> str:
    """Tighter spread → stronger grade, scaled to Stage 2 ``max_spread_pct``."""
    sp = spread_pct(contract.bid, contract.ask)
    if sp is None:
        # Passed Stage 2 contracts already cleared the spread gate; floor at C.
        return "C"
    return _tertile_from_top(sp, float(limits.max_spread_pct))


def _liquidity_quality(contract: Stage2Contract, limits: GateLimits) -> str:
    """Higher liquidity → stronger grade, scaled to Stage 2 ``min_open_interest``."""
    liq = effective_liquidity(contract.open_interest, contract.volume)
    return _tertile_from_floor(liq, float(limits.min_open_interest))


def _premium_quality(contract: Stage2Contract, limits: GateLimits) -> str:
    """Closer to Stage 2 premium mid-band → stronger grade.

    Mid and half-width are derived from ``prem_min`` / ``prem_max``.
    """
    prem_min = float(limits.prem_min)
    prem_max = float(limits.prem_max)
    if prem_max <= prem_min:
        return "C"
    mid = (prem_min + prem_max) / 2.0
    half = (prem_max - prem_min) / 2.0
    dist = abs(float(contract.premium) - mid)
    return _tertile_from_top(dist, half)


def contract_quality_grade(
    contract: Stage2Contract,
    limits: Optional[GateLimits] = None,
    *,
    factors: Optional[Sequence[str]] = None,
) -> str:
    """Contract quality = weaker of spread / liquidity / premium sub-grades.

    For Stage-2-passed contracts the result is always A, B, or C (never D).
    Sub-grades use ``GateLimits`` thresholds; the weakest wins (no blend).
    """
    limits = limits or GateLimits()
    mapping = {
        "spread": _spread_quality(contract, limits),
        "liquidity": _liquidity_quality(contract, limits),
        "premium": _premium_quality(contract, limits),
    }
    keys: Iterable[str] = factors if factors is not None else ("spread", "liquidity", "premium")
    chosen = [mapping[k] for k in keys]
    grade = weaker_grade(*chosen)
    if grade not in CONTRACT_QUALITY_GRADES:
        # Defensive: passed-contract path must not emit D.
        return "C"
    return grade


def final_grade(signal_strength: str, contract_quality: str) -> str:
    """Weaker of signal strength and contract quality. Rejects ``none``."""
    strength = str(signal_strength).strip()
    if strength == "none" or strength.upper() == "NONE":
        raise ValueError("signal strength 'none' cannot produce final_grade")
    return weaker_grade(strength, contract_quality)
