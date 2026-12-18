"""NYSE holiday and early-close calendar (equity core session).

Source: https://www.nyse.com/markets/hours-calendars
(ICE / NYSE Group holiday & early closings for 2026–2027).

Equity core session: 09:30–16:00 ET on regular days.
Early closes listed below end at 13:00 ET.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

MARKET_TZ = ZoneInfo("America/New_York")

# Full closures (no equity trading).
HOLIDAYS: frozenset[date] = frozenset(
    {
        # 2026
        date(2026, 1, 1),
        date(2026, 1, 19),
        date(2026, 2, 16),
        date(2026, 4, 3),
        date(2026, 5, 25),
        date(2026, 6, 19),
        date(2026, 7, 3),  # Independence Day observed
        date(2026, 9, 7),
        date(2026, 11, 26),
        date(2026, 12, 25),
        # 2027
        date(2027, 1, 1),
        date(2027, 1, 18),
        date(2027, 2, 15),
        date(2027, 3, 26),
        date(2027, 5, 31),
        date(2027, 6, 18),  # Juneteenth observed
        date(2027, 7, 5),  # Independence Day observed
        date(2027, 9, 6),
        date(2027, 11, 25),
        date(2027, 12, 24),  # Christmas Day observed
    }
)

# Early close at 1:00 p.m. ET (cash equities).
EARLY_CLOSE: dict[date, time] = {
    date(2026, 11, 27): time(13, 0),  # day after Thanksgiving
    date(2026, 12, 24): time(13, 0),  # Christmas Eve
    date(2027, 11, 26): time(13, 0),  # day after Thanksgiving
}

REGULAR_CLOSE = time(16, 0)
REGULAR_OPEN = time(9, 30)
REC_WINDOW_START = time(9, 35)
# Last new recommendation / expiry last-run: 15 minutes before that day's close.
REC_LEAD_BEFORE_CLOSE = timedelta(minutes=15)
EXIT_BID_DELAY_THRESHOLD_MINUTES = 5.0


def is_holiday(day: date) -> bool:
    return day in HOLIDAYS


def is_weekend(day: date) -> bool:
    return day.weekday() >= 5


def is_trading_day(day: date) -> bool:
    return not is_weekend(day) and not is_holiday(day)


def session_close_time(day: date) -> Optional[time]:
    """Core-session close time, or None if the market is closed all day."""
    if not is_trading_day(day):
        return None
    return EARLY_CLOSE.get(day, REGULAR_CLOSE)


def recommendation_window_end(day: date) -> Optional[time]:
    """Latest clock time for a new recommendation that day (close − 15m)."""
    close = session_close_time(day)
    if close is None:
        return None
    close_dt = datetime.combine(day, close, tzinfo=MARKET_TZ)
    return (close_dt - REC_LEAD_BEFORE_CLOSE).time()


def expiry_close_after(day: date) -> Optional[time]:
    """Earliest time on expiry day to force-close (last run before close)."""
    return recommendation_window_end(day)


def in_recommendation_window(when: datetime) -> bool:
    """True when new Stage3/4 recommendations are allowed."""
    now = when.astimezone(MARKET_TZ) if when.tzinfo else when.replace(tzinfo=MARKET_TZ)
    day = now.date()
    end = recommendation_window_end(day)
    if end is None:
        return False
    t = now.time()
    return REC_WINDOW_START <= t <= end


def should_run_follow_up(when: datetime) -> bool:
    """Follow-up only on trading days (skip holidays and weekends)."""
    now = when.astimezone(MARKET_TZ) if when.tzinfo else when.replace(tzinfo=MARKET_TZ)
    return is_trading_day(now.date())
