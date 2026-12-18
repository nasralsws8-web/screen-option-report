"""Premium-space entry / stop / targets / reward:risk for Stage 3.

Intended path: map Stage 1 stock levels (spot, VWAP, stock stop) into option
premium levels so reward:risk varies by opportunity. Aligns with Stage 4
``entry_reference=ask`` (no mid fill).

All math is deterministic Python — narrative layers must not alter numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

# Fields Stage 3 needs on Stage1Signal for stock→premium conversion.
# Present today on Stage1Signal (optional): vwap only.
# Missing today (must be added by Stage 1 before this path can run):
REQUIRED_STOCK_LEVEL_FIELDS = (
    "spot",        # underlying price at signal_time
    "stock_stop",  # structure / ATR stock stop
    "vwap",        # already optional on Stage1Signal; required here when present path runs
)


@dataclass(frozen=True)
class PlanLimits:
    """TEMPORARY / TUNABLE target multiples (reward in units of stock risk).

    Stock risk = |spot − stock_stop|. Premium risk/reward scale with that move
    via a simple proportional map (no Greeks until Stage 1/2 expose delta).
    """

    # TEMP: TP1/TP2/TP3 at these multiples of stock risk, mirrored in premium space
    target_reward_multiples: Tuple[float, ...] = (1.0, 2.0, 3.0)


@dataclass(frozen=True)
class PremiumPlan:
    """Numbers-only trade plan in USD per share (option premium)."""

    entry: float
    stop_loss: float
    targets: Tuple[float, ...]
    reward_risk: Tuple[float, ...]  # one RR per target
    risk: float
    stock_spot: float
    stock_stop: float
    stock_vwap: float

    @property
    def primary_reward_risk(self) -> float:
        """Reward:risk to TP1 (first target)."""
        if not self.reward_risk:
            raise ValueError("no targets")
        return self.reward_risk[0]


@dataclass(frozen=True)
class MissingStockLevels:
    """Stage1Signal lacks fields needed for variable R:R from stock levels."""

    missing: Tuple[str, ...]
    present: Tuple[str, ...]

    def message(self) -> str:
        miss = ", ".join(self.missing) if self.missing else "(none)"
        have = ", ".join(self.present) if self.present else "(none)"
        return (
            "Stage1Signal missing stock-level fields required for variable "
            f"reward:risk — missing: [{miss}]; present optional/related: [{have}]. "
            "Do not change stage1 from recommendation/; report to coordinator. "
            "Needed: spot (underlying at signal_time), stock_stop, vwap."
        )


def _round_px(value: float) -> float:
    return round(float(value), 4)


def inspect_stock_levels(
    *,
    spot: Optional[float] = None,
    stock_stop: Optional[float] = None,
    vwap: Optional[float] = None,
) -> MissingStockLevels:
    """Return which required stock-level inputs are missing."""
    values = {
        "spot": spot,
        "stock_stop": stock_stop,
        "vwap": vwap,
    }
    missing: List[str] = []
    present: List[str] = []
    for name in REQUIRED_STOCK_LEVEL_FIELDS:
        val = values.get(name)
        if val is None:
            missing.append(name)
        else:
            try:
                if float(val) <= 0:
                    missing.append(name)
                else:
                    present.append(name)
            except (TypeError, ValueError):
                missing.append(name)
    return MissingStockLevels(missing=tuple(missing), present=tuple(present))


def reward_risk_ratio(entry: float, target: float, stop: float) -> float:
    """(target − entry) / (entry − stop). Caps at 10.0 like legacy stock RR."""
    entry_f, target_f, stop_f = float(entry), float(target), float(stop)
    risk = entry_f - stop_f
    reward = target_f - entry_f
    if risk <= 0 or reward <= 0:
        return 0.0
    return round(min(reward / risk, 10.0), 4)


def build_stock_linked_plan(
    *,
    ask: float,
    spot: float,
    stock_stop: float,
    vwap: float,
    side: str,
    limits: PlanLimits | None = None,
) -> PremiumPlan:
    """Map stock spot / stop / VWAP into premium entry / stop / targets.

    ``entry`` = option ask.
    Stock risk = |spot − stock_stop|.
    Premium stop scales by the same fraction of spot risk.
    Stock targets: VWAP distance as 1R reference when it lies in the trade
    direction; otherwise multiples of stock risk. Premium targets mirror those
    stock R multiples so reward:risk varies by opportunity.
    """
    limits = limits or PlanLimits()
    entry = float(ask)
    spot_f = float(spot)
    stop_f = float(stock_stop)
    vwap_f = float(vwap)
    side_l = str(side).lower().strip()

    if entry <= 0:
        raise ValueError("ask/entry must be > 0")
    if spot_f <= 0:
        raise ValueError("spot must be > 0")
    if stop_f <= 0:
        raise ValueError("stock_stop must be > 0")
    if vwap_f <= 0:
        raise ValueError("vwap must be > 0")
    if side_l not in ("long", "short"):
        raise ValueError(f"side must be long or short, got {side!r}")

    if side_l == "long":
        if not (stop_f < spot_f):
            raise ValueError("long stock_stop must be below spot")
        stock_risk = spot_f - stop_f
    else:
        if not (stop_f > spot_f):
            raise ValueError("short stock_stop must be above spot")
        stock_risk = stop_f - spot_f

    stock_risk_frac = stock_risk / spot_f
    if stock_risk_frac <= 0 or stock_risk_frac >= 1:
        raise ValueError("stock risk fraction must be in (0, 1)")

    premium_risk = entry * stock_risk_frac
    stop_loss = entry - premium_risk
    if stop_loss <= 0:
        raise ValueError("premium stop_loss must stay > 0")

    multiples: Sequence[float] = limits.target_reward_multiples
    if not multiples:
        raise ValueError("at least one target multiple is required")
    if any(float(m) <= 0 for m in multiples):
        raise ValueError("target multiples must be > 0")

    # VWAP distance as a directional reward hint (varies by opportunity).
    if side_l == "long":
        vwap_reward = max(vwap_f - spot_f, 0.0)  # usually 0 when already above VWAP
        # When price is above VWAP (typical long), use extension beyond VWAP
        # as extra context: reward scale = max(stock_risk, |spot−vwap|).
        ext = abs(spot_f - vwap_f)
    else:
        vwap_reward = max(spot_f - vwap_f, 0.0)
        ext = abs(spot_f - vwap_f)

    # Scale factor: how many stock-risk units the VWAP extension represents.
    # If extension is large vs stop distance, TP1 R expands (variable RR).
    vwap_r = (ext / stock_risk) if stock_risk > 0 else 0.0
    # Blend: each configured multiple is shifted by half of vwap_r so RR varies
    # with |spot−vwap| / stock_risk without requiring separate stock TPs.
    adjusted = tuple(max(float(m) + 0.5 * vwap_r, float(m)) for m in multiples)
    # Keep TP1 at least reflecting pure multiple; RR still varies via vwap_r.
    _ = vwap_reward  # reserved for future stock-TP path when Stage1 emits TPs

    entry_r = _round_px(entry)
    stop_r = _round_px(stop_loss)
    targets = tuple(_round_px(entry + adj * premium_risk) for adj in adjusted)
    reward_risk = tuple(reward_risk_ratio(entry_r, t, stop_r) for t in targets)

    return PremiumPlan(
        entry=entry_r,
        stop_loss=stop_r,
        targets=targets,
        reward_risk=reward_risk,
        risk=_round_px(premium_risk),
        stock_spot=_round_px(spot_f),
        stock_stop=_round_px(stop_f),
        stock_vwap=_round_px(vwap_f),
    )
