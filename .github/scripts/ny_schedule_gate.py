#!/usr/bin/env python3
"""
America/New_York session gate for the legacy GitHub Actions workflows.

Prefer native workflow `timezone: America/New_York` on cron entries.
This gate checks the NYSE calendar (weekends, holidays, that day's close)
plus each workflow's session hours with late tolerance (default 10 minutes).
It must NEVER require exact minute alignment — Actions often starts 1–10
minutes after the cron minute.

Uses `stage_pipeline.nyse_calendar` (stdlib only; safe before pip install).
Does not change screener, Telegram, or stage calculation logic.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from stage_pipeline.nyse_calendar import (  # noqa: E402
    is_trading_day,
    session_close_time,
)

NY = ZoneInfo("America/New_York")
LATE_TOLERANCE_MINUTES = 10

KIND_START = {
    "full_scan": time(9, 0),
    "price_update": time(10, 0),
    "prebreakout": time(8, 0),
}
EOD_ANCHORS = (time(16, 30), time(17, 30))
KINDS = ("full_scan", "price_update", "eod", "prebreakout")


def _clock_minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _to_ny(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(NY)
    if now.tzinfo is None:
        return now.replace(tzinfo=NY)
    return now.astimezone(NY)


def should_run(kind: str, now: datetime | None = None) -> bool:
    """True when this workflow may run at `now` on the NYSE calendar."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind: {kind}")

    local = _to_ny(now)
    day = local.date()
    if not is_trading_day(day):
        return False

    close = session_close_time(day)
    if close is None:
        return False

    mins = _clock_minutes(local.time().replace(second=0, microsecond=0))
    tol = LATE_TOLERANCE_MINUTES
    close_m = _clock_minutes(close)

    if kind in KIND_START:
        start_m = _clock_minutes(KIND_START[kind])
        return start_m <= mins <= close_m + tol

    # EOD stays on its post-close anchors. Early-close days still use 16:30
    # and 17:30 because those times remain after a 13:00 close.
    for anchor in EOD_ANCHORS:
        a = _clock_minutes(anchor)
        if a <= mins <= a + tol:
            return True
    return False


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--kind", required=True, choices=list(KINDS))
    p.add_argument("--now", default=None, help="ISO-8601 override")
    args = p.parse_args(argv)
    now = datetime.fromisoformat(args.now) if args.now else None
    run = should_run(args.kind, now)
    local = _to_ny(now)
    close = session_close_time(local.date())
    close_s = close.strftime("%H:%M") if close else "closed"
    print(
        f"ny_schedule_gate kind={args.kind} run={str(run).lower()} "
        f"now_ny={local.isoformat()} close_ny={close_s} late_tol={LATE_TOLERANCE_MINUTES}m"
    )
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(f"run={'true' if run else 'false'}\n")
            fh.write(f"now_ny={local.isoformat()}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
