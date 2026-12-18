"""Stage 3 trade plan: option ask entry + stock stop/targets/R:R.

No delta. Do **not** convert stock risk into invented option premium stop/target
prices. Exit levels are stock prices; ``reward_risk`` is computed on the stock.

- ``entry`` = option ask (USD per share premium; Stage 4 alignment)
- ``stop_loss`` / ``targets`` = stock USD levels (exit when stock hits them)
- ``reward_risk`` = stock (target − spot) / (spot − stop) [long], mirrored for short

Expected Stage 1 fields (optional on the typed model until Stage1 lands them):
``spot``, ``vwap``, ``stock_stop`` (= VWAP). Stock targets default to
``spot ± |spot − VWAP| × {1,2,3}``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

REQUIRED_STOCK_LEVEL_FIELDS = (
    "spot",   # underlying at signal_time — reject if missing (legacy)
    "vwap",   # also used as stock_stop when stock_stop omitted
)

# stock_stop is derived as VWAP when omitted; listed for messaging clarity.
OPTIONAL_STOCK_LEVEL_FIELDS = ("stock_stop",)


@dataclass(frozen=True)
class PlanLimits:
    """TEMPORARY / TUNABLE stock-plan defaults."""

    # TEMP: TP1/TP2/TP3 at these multiples of |spot − VWAP|
    target_reward_multiples: Tuple[float, ...] = (1.0, 2.0, 3.0)
    # TEMP: reject when |spot − VWAP| / spot is below this (avoids tiny-R inflation)
    min_spot_vwap_frac: float = 0.0025  # 0.25%


@dataclass(frozen=True)
class StockPlan:
    """Numbers-only plan: option entry + stock exit levels.

    ``reward_risk`` is exit-plan geometry only (1R/2R/3R vs stop). It is **not**
    a quality metric and must not feed ``final_grade`` or ranking.
    """

    entry: float  # option ask (premium USD/share)
    stop_loss: float  # stock USD
    targets: Tuple[float, ...]  # stock USD (1R/2R/3R from |spot−VWAP|)
    reward_risk: Tuple[float, ...]  # stock R:R per target (geometry only)
    stop_distance_pct: float  # |spot − VWAP| / spot (fraction, e.g. 0.0185 = 1.85%)
    risk: float  # |spot − stock_stop| in stock USD
    stock_spot: float
    stock_stop: float
    stock_vwap: float

    @property
    def primary_reward_risk(self) -> float:
        if not self.reward_risk:
            raise ValueError("no targets")
        return self.reward_risk[0]


# Back-compat alias used by older imports/tests in-flight.
PremiumPlan = StockPlan


@dataclass(frozen=True)
class MissingStockLevels:
    """Stage1Signal lacks fields needed for stock-level R:R."""

    missing: Tuple[str, ...]
    present: Tuple[str, ...]

    def message(self) -> str:
        miss = ", ".join(self.missing) if self.missing else "(none)"
        have = ", ".join(self.present) if self.present else "(none)"
        if "spot" in self.missing:
            return (
                "reject: missing spot (legacy Stage1Signal without underlying "
                f"price at signal_time) — missing: [{miss}]; present: [{have}]"
            )
        return (
            "Stage1Signal missing stock-level fields required for variable "
            f"reward:risk — missing: [{miss}]; present: [{have}]. "
            "Needed: spot, vwap (stock_stop defaults to vwap)."
        )


class PlanRejected(ValueError):
    """Recommendation rejected for plan geometry (e.g. tiny spot−VWAP)."""


def _round_px(value: float) -> float:
    return round(float(value), 4)


def inspect_stock_levels(
    *,
    spot: Optional[float] = None,
    stock_stop: Optional[float] = None,
    vwap: Optional[float] = None,
) -> MissingStockLevels:
    """Return which required stock-level inputs are missing.

    ``stock_stop`` is optional when ``vwap`` is present (stop defaults to VWAP).
    """
    missing: List[str] = []
    present: List[str] = []

    def _ok(val: Optional[float]) -> bool:
        if val is None:
            return False
        try:
            return float(val) > 0
        except (TypeError, ValueError):
            return False

    if _ok(spot):
        present.append("spot")
    else:
        missing.append("spot")

    if _ok(vwap):
        present.append("vwap")
    else:
        missing.append("vwap")

    if _ok(stock_stop):
        present.append("stock_stop")
    # else: derived from vwap — not required in missing list when vwap present

    return MissingStockLevels(missing=tuple(missing), present=tuple(present))


def stock_reward_risk(
    *,
    spot: float,
    target: float,
    stop: float,
    side: str,
) -> float:
    """Stock R:R. Caps at 10.0. No premium conversion."""
    spot_f, target_f, stop_f = float(spot), float(target), float(stop)
    side_l = str(side).lower().strip()
    if side_l == "long":
        risk, reward = spot_f - stop_f, target_f - spot_f
    elif side_l == "short":
        risk, reward = stop_f - spot_f, spot_f - target_f
    else:
        raise ValueError(f"side must be long or short, got {side!r}")
    if risk <= 0 or reward <= 0:
        return 0.0
    return round(min(reward / risk, 10.0), 4)


def reward_risk_ratio(entry: float, target: float, stop: float) -> float:
    """Legacy name: long-only (target − entry) / (entry − stop) on stock levels."""
    return stock_reward_risk(spot=entry, target=target, stop=stop, side="long")


def build_stock_plan(
    *,
    ask: float,
    spot: float,
    vwap: float,
    side: str,
    stock_stop: Optional[float] = None,
    limits: PlanLimits | None = None,
) -> StockPlan:
    """Build plan with option ask entry and stock stop/targets/R:R.

    ``stock_stop`` defaults to ``vwap``. Targets:
    long  → spot + |spot−VWAP| × multiples
    short → spot − |spot−VWAP| × multiples

    Rejects when |spot − VWAP| / spot is below ``min_spot_vwap_frac``.
    """
    limits = limits or PlanLimits()
    entry = float(ask)
    spot_f = float(spot)
    vwap_f = float(vwap)
    stop_f = float(stock_stop) if stock_stop is not None else vwap_f
    side_l = str(side).lower().strip()

    if entry <= 0:
        raise ValueError("ask/entry must be > 0")
    if spot_f <= 0:
        raise ValueError("spot must be > 0")
    if vwap_f <= 0:
        raise ValueError("vwap must be > 0")
    if stop_f <= 0:
        raise ValueError("stock_stop must be > 0")
    if side_l not in ("long", "short"):
        raise ValueError(f"side must be long or short, got {side!r}")

    unit = abs(spot_f - vwap_f)
    stop_distance_pct = unit / spot_f
    min_frac = float(limits.min_spot_vwap_frac)
    if min_frac < 0:
        raise ValueError("min_spot_vwap_frac must be >= 0")
    if stop_distance_pct < min_frac:
        raise PlanRejected(
            f"reject: spot_vwap_distance_too_small "
            f"(stop_distance_pct={stop_distance_pct:.6f} < {min_frac})"
        )

    if side_l == "long":
        if not (stop_f < spot_f):
            raise ValueError("long stock_stop (VWAP) must be below spot")
        stock_risk = spot_f - stop_f
    else:
        if not (stop_f > spot_f):
            raise ValueError("short stock_stop (VWAP) must be above spot")
        stock_risk = stop_f - spot_f

    multiples: Sequence[float] = limits.target_reward_multiples
    if not multiples:
        raise ValueError("at least one target multiple is required")
    if any(float(m) <= 0 for m in multiples):
        raise ValueError("target multiples must be > 0")

    # R-unit for targets is |spot − VWAP| (not a premium conversion).
    if side_l == "long":
        targets = tuple(_round_px(spot_f + unit * float(m)) for m in multiples)
    else:
        targets = tuple(_round_px(spot_f - unit * float(m)) for m in multiples)
        # Keep targets positive
        targets = tuple(max(t, _round_px(spot_f * 0.05)) for t in targets)

    entry_r = _round_px(entry)
    stop_r = _round_px(stop_f)
    reward_risk = tuple(
        stock_reward_risk(spot=spot_f, target=t, stop=stop_f, side=side_l)
        for t in targets
    )

    return StockPlan(
        entry=entry_r,
        stop_loss=stop_r,
        targets=targets,
        reward_risk=reward_risk,
        stop_distance_pct=round(stop_distance_pct, 6),
        risk=_round_px(stock_risk),
        stock_spot=_round_px(spot_f),
        stock_stop=stop_r,
        stock_vwap=_round_px(vwap_f),
    )


def build_stock_linked_plan(
    *,
    ask: float,
    spot: float,
    stock_stop: float,
    vwap: float,
    side: str,
    limits: PlanLimits | None = None,
) -> StockPlan:
    """Compatibility wrapper — same as ``build_stock_plan`` (no premium conversion)."""
    return build_stock_plan(
        ask=ask,
        spot=spot,
        vwap=vwap,
        side=side,
        stock_stop=stock_stop,
        limits=limits,
    )
