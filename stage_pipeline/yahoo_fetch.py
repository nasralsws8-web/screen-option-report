"""
Yahoo / yfinance fetch helpers for the experimental stage pipeline.

Same free approach as cheap_options_screener_v3.py (history + option_chain),
but lives outside that file — do not edit the legacy screener.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Sequence
from zoneinfo import ZoneInfo

MARKET_TZ = ZoneInfo("America/New_York")
logger = logging.getLogger(__name__)

_SIGNAL_DIR = Path(__file__).resolve().parents[1] / "signal"
if str(_SIGNAL_DIR) not in sys.path:
    sys.path.insert(0, str(_SIGNAL_DIR))

_YF_SESSION = None


def _yf_session():
    """Lazy session (curl_cffi Chrome impersonation when available)."""
    global _YF_SESSION
    if _YF_SESSION is not None:
        return _YF_SESSION
    try:
        from curl_cffi import requests as _curl_requests

        _YF_SESSION = _curl_requests.Session(impersonate="chrome")
    except ImportError:
        import requests as _req

        _YF_SESSION = _req.Session()
        _YF_SESSION.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36"
                )
            }
        )
    return _YF_SESSION


def _yf():
    import yfinance as yf  # lazy — unit tests offline do not need it installed

    return yf


@dataclass(frozen=True)
class QuoteTiming:
    """Yahoo bar/quote timestamp and age vs a reference instant."""

    quote_time: datetime
    age_minutes: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "yahoo_quote_time": self.quote_time.astimezone(MARKET_TZ).isoformat(
                timespec="seconds"
            ),
            "yahoo_quote_age_minutes": round(float(self.age_minutes), 2),
        }


def _ensure_aware(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        return ts.replace(tzinfo=MARKET_TZ)
    return ts


def quote_age_minutes(quote_time: datetime, now: Optional[datetime] = None) -> float:
    ref = now or datetime.now(timezone.utc)
    qt = _ensure_aware(quote_time).astimezone(timezone.utc)
    ref_u = _ensure_aware(ref).astimezone(timezone.utc)
    return max(0.0, (ref_u - qt).total_seconds() / 60.0)


def fetch_intraday_bars(
    symbol: str,
    *,
    period: str = "1d",
    interval: str = "1m",
    now: Optional[datetime] = None,
    session=None,
):
    """
    Fetch intraday OHLCV bars.

    Returns (bars, quote_timing, last_close).
    """
    from vwap_signal import Bar  # noqa: WPS433 — signal/ on sys.path

    yt = _yf().Ticker(symbol.upper().strip(), session=session or _yf_session())
    hist = yt.history(period=period, interval=interval)
    if hist is None or hist.empty:
        return [], None, None

    bars = []
    for idx, row in hist.iterrows():
        if hasattr(idx, "to_pydatetime"):
            ts = idx.to_pydatetime()
        else:
            ts = datetime.fromisoformat(str(idx))
        bars.append(
            Bar(
                ts=_ensure_aware(ts),
                open=float(row["Open"]),
                high=float(row["High"]),
                low=float(row["Low"]),
                close=float(row["Close"]),
                volume=float(row["Volume"] if "Volume" in row else 0.0),
            )
        )
    bars.sort(key=lambda b: b.ts)
    last = bars[-1]
    timing = QuoteTiming(
        quote_time=last.ts,
        age_minutes=quote_age_minutes(last.ts, now=now),
    )
    return bars, timing, float(last.close)


def _row_num(row, *keys: str) -> Optional[float]:
    for key in keys:
        if key in row and row[key] is not None:
            try:
                return float(row[key])
            except (TypeError, ValueError):
                continue
    return None


def option_candidates_from_chain(
    symbol: str,
    chain_calls,
    chain_puts,
    *,
    underlying_price: Optional[float],
    expiry: str,
) -> list[dict[str, Any]]:
    """Convert Yahoo call/put frames for one expiry into Stage2 candidate dicts."""
    out: list[dict[str, Any]] = []
    sym = symbol.upper().strip()
    for right, frame in (("call", chain_calls), ("put", chain_puts)):
        if frame is None:
            continue
        try:
            empty = bool(frame.empty)
        except Exception:
            empty = len(frame) == 0
        if empty:
            continue
        for _, row in frame.iterrows():
            bid = _row_num(row, "bid", "Bid")
            ask = _row_num(row, "ask", "Ask")
            strike = _row_num(row, "strike", "Strike")
            if bid is None or ask is None or strike is None:
                continue
            if ask <= 0 or bid < 0 or ask < bid:
                continue
            opt_sym = str(
                row.get("contractSymbol")
                or row.get("contract_symbol")
                or (
                    f"{sym}{expiry.replace('-', '')}"
                    f"{'C' if right == 'call' else 'P'}"
                    f"{int(strike * 1000):08d}"
                )
            )
            out.append(
                {
                    "underlying": sym,
                    "option_symbol": opt_sym,
                    "right": right,
                    "strike": float(strike),
                    "expiry": str(expiry)[:10],
                    "bid": float(bid),
                    "ask": float(ask),
                    "volume": _row_num(row, "volume", "Volume"),
                    "open_interest": _row_num(row, "openInterest", "open_interest"),
                    "underlying_price": underlying_price,
                }
            )
    return out


def fetch_option_candidates(
    symbol: str,
    *,
    underlying_price: Optional[float],
    max_dte: int = 10,
    min_dte: int = 1,
    now: Optional[datetime] = None,
    session=None,
    max_expiries: int = 4,
) -> tuple[list[dict[str, Any]], Optional[QuoteTiming]]:
    """Fetch near-dated Yahoo option chains as Stage2 candidate dicts."""
    yt = _yf().Ticker(symbol.upper().strip(), session=session or _yf_session())
    try:
        expiries: Sequence[str] = tuple(yt.options or ())
    except Exception as exc:
        logger.warning("options list failed for %s: %s", symbol, exc)
        return [], None

    ref = (now or datetime.now(MARKET_TZ)).astimezone(MARKET_TZ).date()
    chosen: list[str] = []
    for exp in expiries:
        try:
            exp_d = datetime.strptime(str(exp)[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        dte = (exp_d - ref).days
        if min_dte <= dte <= max_dte:
            chosen.append(str(exp)[:10])
        if len(chosen) >= max_expiries:
            break

    candidates: list[dict[str, Any]] = []
    quote_timing: Optional[QuoteTiming] = None
    for exp in chosen:
        try:
            chain = yt.option_chain(exp)
        except Exception as exc:
            logger.warning("option_chain %s %s failed: %s", symbol, exp, exc)
            continue
        batch = option_candidates_from_chain(
            symbol,
            getattr(chain, "calls", None),
            getattr(chain, "puts", None),
            underlying_price=underlying_price,
            expiry=exp,
        )
        candidates.extend(batch)
        if quote_timing is None:
            fetched = now or datetime.now(MARKET_TZ)
            quote_timing = QuoteTiming(
                quote_time=_ensure_aware(fetched),
                age_minutes=0.0,
            )
    return candidates, quote_timing
