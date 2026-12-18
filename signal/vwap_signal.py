"""
VWAP + volume signals for Stage 1.

Uses only bars with timestamp <= signal_time (no look-ahead).
Does not implement or widen existing BUY/execution gates in the legacy screener.

Cutover (session VWAP): VWAP is cumulative from the RTH open through signal_time
over the session-filtered bars the live orchestrator already supplies. Relative
volume still uses a trailing lookback average, but excludes the 09:30 ET opening
auction bar. Actionable long/short are not computed after the recommendation
window ends (same window as the orchestrator: last new rec 15 minutes before
that day's NYSE close, including early closes) — rows use notes
``outside_signal_window`` instead.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Sequence

# Repo root so Stage1 can reuse the orchestrator NYSE calendar without a package install.
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from stage_pipeline.nyse_calendar import (  # noqa: E402
    MARKET_TZ,
    REGULAR_OPEN,
    in_recommendation_window,
)

OUTSIDE_SIGNAL_WINDOW = "outside_signal_window"


class SignalSide(str, Enum):
    LONG = "long"
    SHORT = "short"
    NONE = "none"
    PENDING = "pending"


class Strength(str, Enum):
    A = "A"
    B = "B"
    C = "C"
    D = "D"
    NONE = "none"


@dataclass(frozen=True)
class Bar:
    """OHLCV bar. `ts` must be timezone-aware for market work."""

    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass(frozen=True)
class VwapVolumeResult:
    signal: SignalSide
    strength: Strength
    vwap: float | None
    volume: float | None
    volume_ratio: float | None
    price: float | None
    notes: str


def _ensure_aware(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware (prefer America/New_York)")
    return ts


def bars_as_of(bars: Sequence[Bar], signal_time: datetime) -> list[Bar]:
    """Keep bars at or before signal_time only."""
    st = _ensure_aware(signal_time)
    out: list[Bar] = []
    for b in bars:
        bt = _ensure_aware(b.ts)
        if bt <= st:
            out.append(b)
    out.sort(key=lambda x: x.ts)
    return out


def typical_price(bar: Bar) -> float:
    return (bar.high + bar.low + bar.close) / 3.0


def compute_vwap(bars: Sequence[Bar]) -> float | None:
    if not bars:
        return None
    num = 0.0
    den = 0.0
    for b in bars:
        v = float(b.volume)
        if v < 0:
            continue
        num += typical_price(b) * v
        den += v
    if den <= 0:
        return None
    return num / den


def average_volume(bars: Sequence[Bar]) -> float | None:
    if not bars:
        return None
    vols = [float(b.volume) for b in bars if float(b.volume) >= 0]
    if not vols:
        return None
    return sum(vols) / len(vols)


def grade_strength(abs_ext_pct: float, volume_ratio: float) -> Strength:
    """Map extension beyond VWAP + relative volume to A–D."""
    if abs_ext_pct >= 0.01 and volume_ratio >= 1.5:
        return Strength.A
    if abs_ext_pct >= 0.005 and volume_ratio >= 1.2:
        return Strength.B
    if abs_ext_pct >= 0.0025 and volume_ratio >= 1.0:
        return Strength.C
    if abs_ext_pct > 0 and volume_ratio >= 0.8:
        return Strength.D
    return Strength.NONE


def is_opening_auction_bar(bar: Bar) -> bool:
    """True for the 09:30 ET RTH open bar (opening auction / first minute)."""
    ts = _ensure_aware(bar.ts).astimezone(MARKET_TZ)
    return ts.hour == REGULAR_OPEN.hour and ts.minute == REGULAR_OPEN.minute


def volume_average_bars(
    bars: Sequence[Bar],
    *,
    lookback: int,
) -> list[Bar]:
    """
    Trailing bars for relative-volume average.

    Uses the last `lookback` bars and drops the 09:30 ET opening auction bar.
    """
    window = list(bars[-lookback:]) if lookback > 0 else list(bars)
    return [b for b in window if not is_opening_auction_bar(b)]


def stock_r_distance(spot: float, vwap: float) -> float:
    """1R distance between spot and VWAP: |spot − vwap|."""
    return abs(float(spot) - float(vwap))


def stock_targets_from_vwap(
    spot: float,
    vwap: float,
    side: SignalSide,
) -> tuple[float, float, float] | None:
    """
    Stock take-profit levels at 1R / 2R / 3R from spot.

    R = |spot − vwap|. Long adds +R/+2R/+3R; short subtracts.
    Returns None when side is not long/short or R is zero.
    Does not change signal side or strength — levels only.
    """
    if side not in (SignalSide.LONG, SignalSide.SHORT):
        return None
    r = stock_r_distance(spot, vwap)
    if r <= 0:
        return None
    sign = 1.0 if side is SignalSide.LONG else -1.0
    spot_f = float(spot)
    return (
        round(spot_f + sign * r * 1.0, 6),
        round(spot_f + sign * r * 2.0, 6),
        round(spot_f + sign * r * 3.0, 6),
    )


def vwap_volume_signal(
    bars: Sequence[Bar],
    signal_time: datetime,
    *,
    lookback: int = 20,
    min_bars: int = 5,
    volume_confirm: float = 1.0,
) -> VwapVolumeResult:
    """
    long: price > VWAP and volume_ratio >= volume_confirm
    short: price < VWAP and volume_ratio >= volume_confirm
    else none

    VWAP is session-cumulative over bars <= signal_time (RTH open → signal).
    Relative volume averages the last `lookback` prior bars, excluding the
    09:30 ET opening auction bar. Outside the recommendation window → none
    with notes ``outside_signal_window`` (no actionable side).
    """
    if not in_recommendation_window(signal_time):
        return VwapVolumeResult(
            signal=SignalSide.NONE,
            strength=Strength.NONE,
            vwap=None,
            volume=None,
            volume_ratio=None,
            price=None,
            notes=OUTSIDE_SIGNAL_WINDOW,
        )

    available = bars_as_of(bars, signal_time)
    if len(available) < min_bars:
        return VwapVolumeResult(
            signal=SignalSide.NONE,
            strength=Strength.NONE,
            vwap=None,
            volume=None,
            volume_ratio=None,
            price=None,
            notes=f"insufficient_bars:{len(available)}<{min_bars}",
        )

    # Session VWAP: all bars from open through signal_time (caller supplies
    # session-filtered bars; we only enforce <= signal_time here).
    vwap = compute_vwap(available)
    last = available[-1]
    price = float(last.close)
    vol = float(last.volume)
    # Average excludes the current bar when possible (avoids trivial self-confirm).
    prior = available[:-1] if len(available) > 1 else list(available)
    hist = volume_average_bars(prior, lookback=lookback)
    avg = average_volume(hist)
    if vwap is None or avg is None or avg <= 0:
        return VwapVolumeResult(
            signal=SignalSide.NONE,
            strength=Strength.NONE,
            vwap=vwap,
            volume=vol,
            volume_ratio=None,
            price=price,
            notes="vwap_or_avg_volume_unavailable",
        )

    vol_ratio = vol / avg
    ext = (price - vwap) / vwap
    abs_ext = abs(ext)

    if price > vwap and vol_ratio >= volume_confirm:
        side = SignalSide.LONG
    elif price < vwap and vol_ratio >= volume_confirm:
        side = SignalSide.SHORT
    else:
        return VwapVolumeResult(
            signal=SignalSide.NONE,
            strength=Strength.NONE,
            vwap=round(vwap, 6),
            volume=vol,
            volume_ratio=round(vol_ratio, 4),
            price=price,
            notes="no_vwap_volume_confirm",
        )

    strength = grade_strength(abs_ext, vol_ratio)
    if strength is Strength.NONE:
        # Confirmed side but weak extension — keep side with D floor when confirm passed.
        strength = Strength.D

    return VwapVolumeResult(
        signal=side,
        strength=strength,
        vwap=round(vwap, 6),
        volume=vol,
        volume_ratio=round(vol_ratio, 4),
        price=price,
        notes=f"ext={ext:.4f};vol_ratio={vol_ratio:.3f}",
    )
