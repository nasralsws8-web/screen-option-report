"""
America/New_York (DST-aware) scan schedule for Stage 1 / screener runs.

Canonical market windows live here in ET. GitHub Actions should schedule with
`timezone: America/New_York` (supported since March 2026). Any backup gate must
only check **session hours** (with delay tolerance) — never exact minute grids.
GitHub runners often start 1–10+ minutes late; `minute % N == 0` would cancel them.

Does not widen BUY/execution gates — timing only.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from enum import Enum
from typing import Iterable
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")

# Allow Actions / VPS start delay after a nominal slot or session end.
LATE_TOLERANCE_MINUTES = 10


class ScanKind(str, Enum):
    FULL_SCAN = "full_scan"
    PRICE_UPDATE = "price_update"
    EOD = "eod"


# Nominal ET windows (cron cadence is owned by workflow timezone crons).
FULL_SCAN_START = time(9, 0)
FULL_SCAN_END = time(16, 0)  # includes close slot; + LATE_TOLERANCE after

PRICE_UPDATE_START = time(10, 0)
PRICE_UPDATE_END = time(16, 0)

# EOD anchors: allow [anchor, anchor + LATE_TOLERANCE]
EOD_ANCHORS = (time(16, 30), time(17, 30))

GITHUB_NY_TIMEZONE = "America/New_York"


def to_ny(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(NY)
    if now.tzinfo is None:
        return now.replace(tzinfo=NY)
    return now.astimezone(NY)


def is_weekday(local: datetime) -> bool:
    return local.weekday() < 5


def _clock_minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _local_clock(local: datetime) -> time:
    return local.time().replace(second=0, microsecond=0)


def in_session_hours(
    now: datetime | None,
    start: time,
    end: time,
    *,
    late_tolerance_minutes: int = LATE_TOLERANCE_MINUTES,
) -> bool:
    """
    True if NY local time is in [start, end + late_tolerance] on a weekday.

    No exact-minute alignment. A run scheduled for 10:15 that starts at 10:18
    still passes when 10:18 is inside the session window.
    """
    local = to_ny(now)
    if not is_weekday(local):
        return False
    mins = _clock_minutes(_local_clock(local))
    start_m = _clock_minutes(start)
    end_m = _clock_minutes(end) + max(0, int(late_tolerance_minutes))
    return start_m <= mins <= end_m


def _near_anchor(
    now: datetime | None,
    anchors: tuple[time, ...],
    *,
    late_tolerance_minutes: int = LATE_TOLERANCE_MINUTES,
) -> bool:
    """True if within [anchor, anchor + tolerance] for any anchor (weekday)."""
    local = to_ny(now)
    if not is_weekday(local):
        return False
    mins = _clock_minutes(_local_clock(local))
    tol = max(0, int(late_tolerance_minutes))
    for anchor in anchors:
        a = _clock_minutes(anchor)
        if a <= mins <= a + tol:
            return True
    return False


def should_run_full_scan(now: datetime | None = None) -> bool:
    return in_session_hours(now, FULL_SCAN_START, FULL_SCAN_END)


def should_run_price_update(now: datetime | None = None) -> bool:
    return in_session_hours(now, PRICE_UPDATE_START, PRICE_UPDATE_END)


def should_run_eod(now: datetime | None = None) -> bool:
    return _near_anchor(now, EOD_ANCHORS)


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
        "late_tolerance_minutes": LATE_TOLERANCE_MINUTES,
    }


def proposed_github_crons() -> dict[str, list[dict[str, str]]]:
    """Native NY-timezone cron entries for workflows (no UTC conversion)."""
    tz = GITHUB_NY_TIMEZONE
    return {
        "run_screener.yml": [
            {"cron": "*/5 9 * * 1-5", "timezone": tz},
            {"cron": "*/15 10-15 * * 1-5", "timezone": tz},
            {"cron": "0 16 * * 1-5", "timezone": tz},
        ],
        "price_update.yml": [
            {"cron": "*/5 10-15 * * 1-5", "timezone": tz},
            {"cron": "0 16 * * 1-5", "timezone": tz},
        ],
        "eod_outcome.yml": [
            {"cron": "30 16 * * 1-5", "timezone": tz},
            {"cron": "30 17 * * 1-5", "timezone": tz},
        ],
    }


def iter_session_minutes(
    day: datetime,
    kind: ScanKind | str,
) -> Iterable[datetime]:
    """NY minutes in the day where the soft session gate would allow a run."""
    local_day = to_ny(day).replace(hour=0, minute=0, second=0, microsecond=0)
    k = ScanKind(kind)
    for minutes in range(0, 24 * 60):
        ts = local_day + timedelta(minutes=minutes)
        if should_run(k, ts):
            yield ts
