"""
Yahoo / yfinance fetch helpers for the experimental stage pipeline.

Same free approach as cheap_options_screener_v3.py (history + option_chain),
but lives outside that file — do not edit the legacy screener.

Stock bar time and option last-trade time are tracked separately.
Never substitute wall-clock / run time for a missing option lastTradeDate.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from datetime import datetime, time, timezone
from math import isnan
from pathlib import Path
from typing import Any, Optional, Sequence
from zoneinfo import ZoneInfo

MARKET_TZ = ZoneInfo("America/New_York")
logger = logging.getLogger(__name__)

REASON_LAST_TRADE_MISSING = "lastTradeDate_missing"
REASON_LAST_TRADE_UNPARSEABLE = "lastTradeDate_unparseable"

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
    """Stock (underlying) bar/quote timestamp and age vs a reference instant."""

    quote_time: datetime
    age_minutes: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "stock_quote_time": self.quote_time.astimezone(MARKET_TZ).isoformat(
                timespec="seconds"
            ),
            "stock_quote_age_minutes": round(float(self.age_minutes), 2),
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


def parse_option_last_trade(
    raw: Any,
    *,
    now: Optional[datetime] = None,
) -> tuple[Optional[str], Optional[float], Optional[str]]:
    """
    Parse Yahoo option ``lastTradeDate`` into ISO time + age minutes.

    Returns (option_last_trade_time, option_last_trade_age_minutes, missing_reason).
    When lastTradeDate is absent/unusable → times are None with a clear reason.
    Never substitutes wall-clock / run time.
    """
    if raw is None:
        return None, None, REASON_LAST_TRADE_MISSING
    # pandas / numpy NaT
    try:
        if raw != raw:  # NaN
            return None, None, REASON_LAST_TRADE_MISSING
    except Exception:
        pass
    try:
        import pandas as pd

        if isinstance(raw, pd.Timestamp):
            if pd.isna(raw):
                return None, None, REASON_LAST_TRADE_MISSING
            ts = raw.to_pydatetime()
        else:
            ts = None
    except ImportError:
        ts = None

    if ts is None:
        if hasattr(raw, "to_pydatetime"):
            try:
                ts = raw.to_pydatetime()
            except Exception:
                ts = None
        elif isinstance(raw, datetime):
            ts = raw
        elif isinstance(raw, (int, float)):
            # Yahoo sometimes exposes unix seconds.
            try:
                epoch = float(raw)
                if epoch > 1e12:  # ms
                    epoch /= 1000.0
                ts = datetime.fromtimestamp(epoch, tz=timezone.utc)
            except (OverflowError, OSError, ValueError):
                ts = None
        else:
            text = str(raw).strip()
            if not text or text.lower() in {"nan", "nat", "none", "null"}:
                return None, None, REASON_LAST_TRADE_MISSING
            try:
                ts = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except ValueError:
                return None, None, REASON_LAST_TRADE_UNPARSEABLE

    if ts is None:
        return None, None, REASON_LAST_TRADE_UNPARSEABLE

    aware = _ensure_aware(ts)
    iso = aware.astimezone(MARKET_TZ).isoformat(timespec="seconds")
    age = round(quote_age_minutes(aware, now=now), 2)
    return iso, age, None


def filter_session_complete_bars(
    bars: Sequence[Any],
    *,
    now: datetime,
    session_open: time = time(9, 30),
) -> list:
    """Keep only today's RTH bars from session open; drop the unfinished minute."""
    now_ny = _ensure_aware(now).astimezone(MARKET_TZ)
    day = now_ny.date()
    open_dt = datetime.combine(day, session_open, tzinfo=MARKET_TZ)
    # Current minute floor — bar labeled with this stamp is still forming.
    minute_floor = now_ny.replace(second=0, microsecond=0)
    out = []
    for b in bars:
        ts = _ensure_aware(b.ts).astimezone(MARKET_TZ)
        if ts.date() != day:
            continue
        if ts < open_dt:
            continue
        if ts >= minute_floor:
            continue
        out.append(b)
    out.sort(key=lambda x: x.ts)
    return out


def fetch_intraday_bars(
    symbol: str,
    *,
    period: str = "1d",
    interval: str = "1m",
    now: Optional[datetime] = None,
    session=None,
):
    """
    Fetch intraday OHLCV bars for today's session only.

    Drops other calendar days and the unfinished current minute bar.
    Returns (bars, stock_quote_timing, last_close).
    """
    from vwap_signal import Bar  # noqa: WPS433 — signal/ on sys.path

    ref = now or datetime.now(MARKET_TZ)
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
    bars = filter_session_complete_bars(bars, now=ref)
    if not bars:
        return [], None, None
    last = bars[-1]
    timing = QuoteTiming(
        quote_time=last.ts,
        age_minutes=quote_age_minutes(last.ts, now=ref),
    )
    return bars, timing, float(last.close)


def _clean_num(value: Any) -> Optional[float]:
    """Coerce to float; map NaN/inf to None so Stage2 liquidity is not fooled."""
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if isnan(num) or num != num:
        return None
    # Reject infinities the same way — unknown.
    if num == float("inf") or num == float("-inf"):
        return None
    return num


def _row_num(row, *keys: str) -> Optional[float]:
    for key in keys:
        present = False
        raw = None
        if hasattr(row, "get") and key in row:
            present = True
            raw = row.get(key)
        else:
            try:
                raw = row[key]
                present = True
            except Exception:
                continue
        if not present or raw is None:
            continue
        cleaned = _clean_num(raw)
        if cleaned is not None:
            return cleaned
        # Explicit NaN / unusable → treat as missing (None), do not skip to next key.
        return None
    return None


def _row_get(row, *keys: str) -> Any:
    for key in keys:
        if hasattr(row, "get"):
            if key in row:
                return row.get(key)
        try:
            if key in row.index:
                return row[key]
        except Exception:
            pass
        try:
            return row[key]
        except Exception:
            continue
    return None


def option_candidates_from_chain(
    symbol: str,
    chain_calls,
    chain_puts,
    *,
    underlying_price: Optional[float],
    expiry: str,
    now: Optional[datetime] = None,
) -> list[dict[str, Any]]:
    """Convert Yahoo call/put frames for one expiry into Stage2 candidate dicts.

    Each candidate carries option last-trade timing from ``lastTradeDate``
    (separate from stock quote time). Missing lastTradeDate → None + reason.
    """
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
            last_raw = _row_get(row, "lastTradeDate", "lastTradeDate")
            opt_time, opt_age, opt_reason = parse_option_last_trade(
                last_raw, now=now
            )
            cand = {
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
                "option_last_trade_time": opt_time,
                "option_last_trade_age_minutes": opt_age,
                "option_last_trade_missing_reason": opt_reason,
            }
            out.append(cand)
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
) -> list[dict[str, Any]]:
    """Fetch near-dated Yahoo option chains as Stage2 candidate dicts.

    Does not invent a chain-level quote clock. Option timing lives on each
    candidate via ``lastTradeDate`` (see ``option_candidates_from_chain``).
    """
    yt = _yf().Ticker(symbol.upper().strip(), session=session or _yf_session())
    try:
        expiries: Sequence[str] = tuple(yt.options or ())
    except Exception as exc:
        logger.warning("options list failed for %s: %s", symbol, exc)
        return []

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
            now=now,
        )
        candidates.extend(batch)
    return candidates


def option_timing_from_candidates(
    candidates: Sequence[dict[str, Any]],
    option_symbol: Optional[str],
) -> dict[str, Any]:
    """Pull option last-trade timing for a selected OCC symbol from candidates."""
    empty = {
        "option_last_trade_time": None,
        "option_last_trade_age_minutes": None,
        "option_last_trade_missing_reason": "selected_candidate_timing_unavailable",
    }
    if not option_symbol:
        return empty
    want = str(option_symbol)
    for cand in candidates:
        if str(cand.get("option_symbol") or "") != want:
            continue
        reason = cand.get("option_last_trade_missing_reason")
        return {
            "option_last_trade_time": cand.get("option_last_trade_time"),
            "option_last_trade_age_minutes": cand.get("option_last_trade_age_minutes"),
            "option_last_trade_missing_reason": reason,
        }
    return empty


def fetch_option_bid_ask(
    underlying: str,
    option_symbol: str,
    expiry: str,
    *,
    session=None,
) -> tuple[Optional[float], Optional[float]]:
    """Look up current bid/ask for one OCC symbol on its expiry chain."""
    yt = _yf().Ticker(str(underlying).upper().strip(), session=session or _yf_session())
    try:
        chain = yt.option_chain(str(expiry)[:10])
    except Exception as exc:
        logger.warning("option_chain follow-up %s %s: %s", underlying, expiry, exc)
        return None, None
    want = str(option_symbol)
    for frame in (getattr(chain, "calls", None), getattr(chain, "puts", None)):
        if frame is None:
            continue
        try:
            if frame.empty:
                continue
        except Exception:
            pass
        for _, row in frame.iterrows():
            sym = str(row.get("contractSymbol") or row.get("contract_symbol") or "")
            if sym != want:
                continue
            return _row_num(row, "bid", "Bid"), _row_num(row, "ask", "Ask")
    return None, None
