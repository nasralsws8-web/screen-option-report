"""Premium-space entry / stop / targets / reward:risk for Stage 3.

Long-option plan (call on long signal, put on short signal): buy at ask,
risk a fraction of premium to the stop, place targets at reward multiples
of that risk. Aligns with Stage 4 ``entry_reference=ask`` (no mid fill).

All math is deterministic Python — narrative layers must not alter numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence, Tuple


@dataclass(frozen=True)
class PlanLimits:
    """TEMPORARY / TUNABLE premium-plan defaults.

    Keep until Stage 4 outcomes accumulate; then retune. Logic stays:
    entry = ask, stop below entry, targets above entry, RR = reward/risk.
    """

    stop_fraction: float = 0.50  # TEMP: risk 50% of premium to stop
    # TEMP: TP1/TP2/TP3 at 1R / 2R / 3R
    target_reward_multiples: Tuple[float, ...] = (1.0, 2.0, 3.0)


@dataclass(frozen=True)
class PremiumPlan:
    """Numbers-only trade plan in USD per share (option premium)."""

    entry: float
    stop_loss: float
    targets: Tuple[float, ...]
    reward_risk: Tuple[float, ...]  # one RR per target
    risk: float

    @property
    def primary_reward_risk(self) -> float:
        """Reward:risk to TP1 (first target)."""
        if not self.reward_risk:
            raise ValueError("no targets")
        return self.reward_risk[0]


def _round_px(value: float) -> float:
    return round(float(value), 4)


def build_premium_plan(ask: float, limits: PlanLimits | None = None) -> PremiumPlan:
    """Build entry/stop/targets/RR from the option ask.

    Parameters
    ----------
    ask:
        USD per share ask at signal time (Stage 2 contract.ask).
    """
    limits = limits or PlanLimits()
    entry = float(ask)
    if entry <= 0:
        raise ValueError("ask/entry must be > 0")
    stop_fraction = float(limits.stop_fraction)
    if not (0 < stop_fraction < 1):
        raise ValueError("stop_fraction must be in (0, 1)")
    multiples: Sequence[float] = limits.target_reward_multiples
    if not multiples:
        raise ValueError("at least one target multiple is required")
    if any(float(m) <= 0 for m in multiples):
        raise ValueError("target multiples must be > 0")

    risk = entry * stop_fraction
    stop_loss = entry - risk
    targets = tuple(_round_px(entry + float(m) * risk) for m in multiples)
    reward_risk = tuple(round(float(m), 4) for m in multiples)

    return PremiumPlan(
        entry=_round_px(entry),
        stop_loss=_round_px(stop_loss),
        targets=targets,
        reward_risk=reward_risk,
        risk=_round_px(risk),
    )


def reward_risk_ratio(entry: float, target: float, stop: float) -> float:
    """(target − entry) / (entry − stop). Caps at 10.0 like legacy stock RR."""
    entry_f, target_f, stop_f = float(entry), float(target), float(stop)
    risk = entry_f - stop_f
    reward = target_f - entry_f
    if risk <= 0 or reward <= 0:
        return 0.0
    return round(min(reward / risk, 10.0), 4)
