#!/usr/bin/env python3
"""
America/New_York soft session-hours gate for GitHub Actions.

Prefer native workflow `timezone: America/New_York` on cron entries.
This backup gate only checks weekday + session hours with late tolerance
(default 10 minutes). It must NEVER require exact minute alignment —
Actions often starts 1–10 minutes after the cron minute.

Prefers canonical `signal/schedule.py` when present; otherwise uses the
inlined session-hours fallback below.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
LATE_TOLERANCE_MINUTES = 10


def _clock_minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _fallback_should_run(kind: str, now: datetime | None) -> bool:
    local = now or datetime.now(NY)
    if local.tzinfo is None:
        local = local.replace(tzinfo=NY)
    else:
        local = local.astimezone(NY)
    if local.weekday() >= 5:
        return False
    mins = _clock_minutes(local.time().replace(second=0, microsecond=0))
    tol = LATE_TOLERANCE_MINUTES

    if kind == "full_scan":
        # 09:00–16:00 ET + late tolerance (no minute%N)
        return _clock_minutes(time(9, 0)) <= mins <= _clock_minutes(time(16, 0)) + tol
    if kind == "price_update":
        return _clock_minutes(time(10, 0)) <= mins <= _clock_minutes(time(16, 0)) + tol
    if kind == "eod":
        for anchor in (time(16, 30), time(17, 30)):
            a = _clock_minutes(anchor)
            if a <= mins <= a + tol:
                return True
        return False
    raise SystemExit(f"unknown kind: {kind}")


def should_run(kind: str, now: datetime | None = None) -> bool:
    signal_sched = Path("signal/schedule.py")
    if signal_sched.is_file():
        sys.path.insert(0, str(Path("signal").resolve()))
        try:
            from schedule import should_run as canonical  # type: ignore

            return bool(canonical(kind, now))
        except Exception as exc:  # pragma: no cover
            print(f"warn: signal.schedule failed ({exc}); using fallback", file=sys.stderr)
    return _fallback_should_run(kind, now)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--kind", required=True, choices=["full_scan", "price_update", "eod"])
    p.add_argument("--now", default=None, help="ISO-8601 override")
    args = p.parse_args(argv)
    now = datetime.fromisoformat(args.now) if args.now else None
    run = should_run(args.kind, now)
    local = now or datetime.now(NY)
    if local.tzinfo is None:
        local = local.replace(tzinfo=NY)
    else:
        local = local.astimezone(NY)
    print(
        f"ny_schedule_gate kind={args.kind} run={str(run).lower()} "
        f"now_ny={local.isoformat()} late_tol={LATE_TOLERANCE_MINUTES}m"
    )
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(f"run={'true' if run else 'false'}\n")
            fh.write(f"now_ny={local.isoformat()}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
