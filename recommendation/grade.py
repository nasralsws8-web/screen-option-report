"""Grade helpers for Stage 3.

``final_grade`` = weaker of signal strength and contract quality (A > B > C > D).
No compensatory scoring: a strong signal cannot lift a weak contract, and a
strong contract cannot lift a weak signal.
"""

from __future__ import annotations

from typing import Iterable, Optional, Sequence

from contract.gates import effective_liquidity, spread_pct
from contract.models import Stage2Contract

GRADE_ORDER = ("A", "B", "C", "D")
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


def _spread_quality(contract: Stage2Contract) -> str:
    """Tighter spread → stronger grade. Thresholds align under Stage 2 max 10%."""
    sp = spread_pct(contract.bid, contract.ask)
    if sp is None:
        return "D"
    if sp <= 0.025:
        return "A"
    if sp <= 0.05:
        return "B"
    if sp <= 0.075:
        return "C"
    return "D"


def _liquidity_quality(contract: Stage2Contract) -> str:
    """Higher effective liquidity → stronger grade (OI preferred, else volume)."""
    liq = effective_liquidity(contract.open_interest, contract.volume)
    if liq >= 5000:
        return "A"
    if liq >= 2000:
        return "B"
    if liq >= 1000:
        return "C"
    return "D"


def _premium_quality(contract: Stage2Contract, *, band_mid: float = 2.0) -> str:
    """Closer to the Stage 2 premium mid-band → stronger grade."""
    prem = float(contract.premium)
    dist = abs(prem - band_mid)
    if dist <= 0.25:
        return "A"
    if dist <= 0.50:
        return "B"
    if dist <= 0.75:
        return "C"
    return "D"


def contract_quality_grade(
    contract: Stage2Contract,
    *,
    factors: Optional[Sequence[str]] = None,
) -> str:
    """Contract quality = weaker of spread / liquidity / premium sub-grades.

    Sub-grades are evaluated independently; the weakest wins (no blend).
    """
    mapping = {
        "spread": _spread_quality(contract),
        "liquidity": _liquidity_quality(contract),
        "premium": _premium_quality(contract),
    }
    keys: Iterable[str] = factors if factors is not None else ("spread", "liquidity", "premium")
    chosen = [mapping[k] for k in keys]
    return weaker_grade(*chosen)


def final_grade(signal_strength: str, contract_quality: str) -> str:
    """Weaker of signal strength and contract quality. Rejects ``none``."""
    strength = str(signal_strength).strip()
    if strength == "none" or strength.upper() == "NONE":
        raise ValueError("signal strength 'none' cannot produce final_grade")
    return weaker_grade(strength, contract_quality)
