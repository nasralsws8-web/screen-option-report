"""
Live Stage 1 assembly: SPUS provisional compliance + existing VWAP math.

Does not alter ``build_stage1_signal`` / AAOIFI ratio engine. Live runs use
SPUS membership as the compliance gate (preferences 2026-12-19).
"""

from __future__ import annotations

import importlib.util
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, Sequence

from spus import (
    PROVISIONAL_PASS_REASON,
    SpusListSnapshot,
    attach_list_metadata,
)
from vwap_signal import (
    OUTSIDE_SIGNAL_WINDOW,
    Bar,
    SignalSide,
    Strength,
    stock_targets_from_vwap,
    vwap_volume_signal,
)

# Prefer normal import when signal/ is on sys.path; fall back to file load.
try:
    from pipeline import format_signal_time, make_signal_id  # type: ignore
except ImportError:  # pragma: no cover — package name collision environments
    _spec = importlib.util.spec_from_file_location(
        "signal_stage1_pipeline",
        Path(__file__).resolve().parent / "pipeline.py",
    )
    _signal_pipeline = importlib.util.module_from_spec(_spec)
    assert _spec.loader is not None
    _spec.loader.exec_module(_signal_pipeline)
    format_signal_time = _signal_pipeline.format_signal_time
    make_signal_id = _signal_pipeline.make_signal_id


def build_live_stage1_signal(
    *,
    symbol: str,
    signal_time: datetime,
    bars: Sequence[Bar],
    spus: SpusListSnapshot,
    scan_run_id: str | None = None,
    lookback: int = 20,
    volume_confirm: float = 1.0,
    stock_quote_time: Optional[datetime] = None,
    stock_quote_age_minutes: Optional[float] = None,
) -> dict[str, Any]:
    """Emit one Stage1Signal dict with SPUS list metadata on every row.

    Stock quote timing is separate from option last-trade timing (Stage 2+).
    """
    sym = symbol.upper().strip()
    st = format_signal_time(signal_time)
    status, reason = spus.membership(sym)

    base: dict[str, Any] = {
        "signal_id": make_signal_id(sym, signal_time),
        "symbol": sym,
        "signal_time": st,
        "compliance_status": status,
    }
    if scan_run_id:
        base["scan_run_id"] = scan_run_id
    if stock_quote_time is not None:
        base["stock_quote_time"] = format_signal_time(stock_quote_time)
    if stock_quote_age_minutes is not None:
        base["stock_quote_age_minutes"] = round(float(stock_quote_age_minutes), 2)

    if status != "pass":
        base["compliance_reason"] = reason
        base["signal"] = (
            SignalSide.PENDING.value if status == "pending" else SignalSide.NONE.value
        )
        base["strength"] = Strength.NONE.value
        base["notes"] = reason
        return attach_list_metadata(base, spus)

    # Provisional SPUS pass — same VWAP path as pipeline after AAOIFI pass.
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
        base["stock_stop"] = vw.vwap
    if vw.price is not None:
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
        base["notes"] = OUTSIDE_SIGNAL_WINDOW
    else:
        base["notes"] = ";".join(
            n for n in (PROVISIONAL_PASS_REASON, vw.notes) if n
        )
    return attach_list_metadata(base, spus)
