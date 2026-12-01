"""
America/New_York (DST-aware) scan schedule for Stage 1 / screener runs.

GitHub Actions cron is UTC-only. Canonical market windows live here in ET.
Workflows should trigger on a wide UTC grid, then call `should_run` (or
`schedule_gate.py`) so winter/summer both stay aligned to NY time.

Does not widen BUY/execution gates — timing only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from enum import Enum
from typing import Iterable
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")


class ScanKind(str, Enum):
    FULL_SCAN = "full_scan"
    PRICE_UPDATE = "price_update"
    EOD = "eod"


@dataclass(frozen=True)
class ScheduleWindow:
    """Inclusive start, exclusive end, in America/New_York local clock."""

    start: time
    end: time
    every_minutes: int
    label: str


# Intent (same as pre-DST cron, but pinned to ET):
# - First hour after 9:00 ET: every 5 minutes
# - 10:00–15:45 ET: every 15 minutes
# - 16:00 ET: close / final full scan
FULL_SCAN_WINDOWS: tuple[ScheduleWindow, ...] = (
    ScheduleWindow(time(9, 0), time(10, 0), 5, "first_hour"),
    ScheduleWindow(time(10, 0), time(16, 0), 15, "session"),
)

FULL_SCAN_CLOSE = time(16, 0)

# Price updates: every 5 minutes from 10:00 through 16:00 ET (after first-hour full scans).
PRICE_UPDATE_WINDOW = ScheduleWindow(time(10, 0), time(16, 1), 5, "price_update")

# EOD outcome passes (existing workflow intent).
EOD_TIMES = (time(16, 30), time(17, 30))


def to_ny(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(NY)
    if now.tzinfo is None:
        return now.replace(tzinfo=NY)
    return now.astimezone(NY)


def _on_grid(minute: int, every: int) -> bool:
    return every > 0 and minute % every == 0


def _in_window(local: datetime, window: ScheduleWindow) -> bool:
    t = local.time().replace(second=0, microsecond=0)
    if not (window.start <= t < window.end):
        return False
    return _on_grid(t.minute, window.every_minutes)


def is_weekday(local: datetime) -> bool:
    return local.weekday() < 5


def should_run_full_scan(now: datetime | None = None) -> bool:
    local = to_ny(now)
    if not is_weekday(local):
        return False
    t = local.time().replace(second=0, microsecond=0)
    if t == FULL_SCAN_CLOSE:
        return True
    return any(_in_window(local, w) for w in FULL_SCAN_WINDOWS)


def should_run_price_update(now: datetime | None = None) -> bool:
    local = to_ny(now)
    if not is_weekday(local):
        return False
    return _in_window(local, PRICE_UPDATE_WINDOW)


def should_run_eod(now: datetime | None = None) -> bool:
    local = to_ny(now)
    if not is_weekday(local):
        return False
    t = local.time().replace(second=0, microsecond=0)
    return t in EOD_TIMES


def should_run(kind: ScanKind | str, now: datetime | None = None) -> bool:
    k = ScanKind(kind)
    if k is ScanKind.FULL_SCAN:
        return should_run_full_scan(now)
    if k is ScanKind.PRICE_UPDATE:
        return should_run_price_update(now)
    if k is ScanKind.EOD:
        return should_run_eod(now)
    raise ValueError(f"unknown scan kind: {kind}")


def describe(now: datetime | None = None) -> dict:
    local = to_ny(now)
    return {
        "now_ny": local.isoformat(),
        "weekday": is_weekday(local),
        "full_scan": should_run_full_scan(local),
        "price_update": should_run_price_update(local),
        "eod": should_run_eod(local),
    }


# Wide UTC trigger grid: covers 9:00 ET (EDT=13:00 UTC) through 17:30 ET (EST=22:30 UTC).
# The NY gate above is the source of truth; cron alone must not decide market hours.
GITHUB_UTC_CRON_BROAD_WEEKDAY_5MIN = "*/5 13-22 * * 1-5"


def proposed_github_crons() -> dict[str, list[str]]:
    """UTC cron lines that, paired with should_run(), stay DST-safe."""
    return {
        "run_screener.yml": [GITHUB_UTC_CRON_BROAD_WEEKDAY_5MIN],
        "price_update.yml": [GITHUB_UTC_CRON_BROAD_WEEKDAY_5MIN],
        "eod_outcome.yml": [
            # Fire near both EDT and EST wall-clock targets; gate keeps exact ET times.
            "*/30 20-22 * * 1-5",
        ],
    }


def iter_slots(
    day: datetime,
    kind: ScanKind | str,
) -> Iterable[datetime]:
    """All NY slots for a calendar day (testing / docs). `day` may be any tz."""
    local_day = to_ny(day).replace(hour=0, minute=0, second=0, microsecond=0)
    k = ScanKind(kind)
    for minutes in range(0, 24 * 60):
        ts = local_day + timedelta(minutes=minutes)
        if should_run(k, ts):
            yield ts
