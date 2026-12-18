"""
Stage 1 pipeline: AAOIFI compliance → VWAP+volume on pass only → Stage1Signal.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Sequence

from aaoifi import (
    ActivityInput,
    ComplianceStatus,
    FinancialRatios,
    screen_compliance,
)
from vwap_signal import (
    OUTSIDE_SIGNAL_WINDOW,
    Bar,
    SignalSide,
    Strength,
    stock_targets_from_vwap,
    vwap_volume_signal,
)


def format_signal_time(signal_time: datetime) -> str:
    if signal_time.tzinfo is None:
        raise ValueError("signal_time must be timezone-aware")
    # ISO-8601 with offset (contract).
    return signal_time.isoformat()


def make_signal_id(symbol: str, signal_time: datetime) -> str:
    return f"{symbol.upper()}:{format_signal_time(signal_time)}"


def build_stage1_signal(
    *,
    symbol: str,
    signal_time: datetime,
    activity: ActivityInput,
    ratios: FinancialRatios | None,
    bars: Sequence[Bar],
    scan_run_id: str | None = None,
    lookback: int = 20,
    volume_confirm: float = 1.0,
) -> dict[str, Any]:
    """
    Emit one Stage1Signal dict per stage-data-contract.md.

    - fail compliance → signal=none, strength=none
    - pending compliance → signal=pending, strength=none
    - pass → VWAP+volume on bars <= signal_time only
    """
    sym = symbol.upper().strip()
    st = format_signal_time(signal_time)
    compliance = screen_compliance(
        activity, ratios, evaluation_time=signal_time
    )

    base: dict[str, Any] = {
        "signal_id": make_signal_id(sym, signal_time),
        "symbol": sym,
        "signal_time": st,
        "compliance_status": compliance.status.value,
    }
    if compliance.status is not ComplianceStatus.PASS:
        base["compliance_reason"] = compliance.reason

    if scan_run_id:
        base["scan_run_id"] = scan_run_id

    if compliance.status is ComplianceStatus.PENDING:
        base["signal"] = SignalSide.PENDING.value
        base["strength"] = Strength.NONE.value
        base["notes"] = compliance.reason
        return base

    if compliance.status is ComplianceStatus.FAIL:
        base["signal"] = SignalSide.NONE.value
        base["strength"] = Strength.NONE.value
        base["notes"] = compliance.reason
        return base

    # Pass only — run VWAP + volume.
    vw = vwap_volume_signal(
        bars,
        signal_time,
        lookback=lookback,
        volume_confirm=volume_confirm,
    )
    base["signal"] = vw.signal.value
    base["strength"] = (
        Strength.NONE.value
        if vw.signal is SignalSide.NONE
        else vw.strength.value
    )
    if vw.vwap is not None:
        base["vwap"] = vw.vwap
        # Stage 3 stock plan: stop = VWAP level itself (optional; absent when no VWAP).
        base["stock_stop"] = vw.vwap
    if vw.price is not None:
        # Underlying at signal_time (same value already computed as VWAP result price).
        base["spot"] = vw.price
    if vw.volume is not None:
        base["volume"] = vw.volume
    if (
        vw.signal in (SignalSide.LONG, SignalSide.SHORT)
        and vw.price is not None
        and vw.vwap is not None
    ):
        targets = stock_targets_from_vwap(vw.price, vw.vwap, vw.signal)
        if targets is not None:
            base["stock_target_1r"] = targets[0]
            base["stock_target_2r"] = targets[1]
            base["stock_target_3r"] = targets[2]
    if vw.notes == OUTSIDE_SIGNAL_WINDOW:
        # Marker row only — do not mix with compliance prose.
        base["notes"] = OUTSIDE_SIGNAL_WINDOW
    else:
        notes = [compliance.reason, vw.notes]
        base["notes"] = ";".join(n for n in notes if n)
    return base
