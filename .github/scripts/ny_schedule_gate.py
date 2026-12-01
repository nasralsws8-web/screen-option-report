#!/usr/bin/env python3
"""
America/New_York schedule gate for GitHub Actions.

GitHub cron is UTC-only. This script decides run/skip in America/New_York
so EDT (−4) and EST (−5) both keep the same Wall Street clock windows.
Riyadh (Asia/Riyadh, UTC+3, no DST) tables: .github/NY_SCHEDULE_RIYADH.md

Prefers canonical `signal/schedule.py` when present (Stage 1 PR).
Falls back to an inlined copy of the same windows so this workflow PR
can land on main before/without signal/.

Keep fallback windows in sync with signal/schedule.py.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")


def _fallback_should_run(kind: str, now: datetime | None) -> bool:
    local = now or datetime.now(NY)
    if local.tzinfo is None:
        local = local.replace(tzinfo=NY)
    else:
        local = local.astimezone(NY)
    if local.weekday() >= 5:
        return False
    t = local.time().replace(second=0, microsecond=0)

    def on_grid(every: int) -> bool:
        return every > 0 and t.minute % every == 0

    if kind == "full_scan":
        if t == time(16, 0):
            return True
        if time(9, 0) <= t < time(10, 0):
            return on_grid(5)
        if time(10, 0) <= t < time(16, 0):
            return on_grid(15)
        return False
    if kind == "price_update":
        if time(10, 0) <= t <= time(16, 0):
            return on_grid(5)
        return False
    if kind == "eod":
        return t in (time(16, 30), time(17, 30))
    raise SystemExit(f"unknown kind: {kind}")


def should_run(kind: str, now: datetime | None = None) -> bool:
    signal_sched = Path("signal/schedule.py")
    if signal_sched.is_file():
        sys.path.insert(0, str(Path("signal").resolve()))
        try:
            from schedule import should_run as canonical  # type: ignore

            return bool(canonical(kind, now))
        except Exception as exc:  # pragma: no cover - defensive
            print(f"warn: signal.schedule failed ({exc}); using fallback", file=sys.stderr)
    return _fallback_should_run(kind, now)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--kind", required=True, choices=["full_scan", "price_update", "eod"])
    p.add_argument("--now", default=None, help="ISO-8601 override")
    args = p.parse_args(argv)
    now = datetime.fromisoformat(args.now) if args.now else None
    run = should_run(args.kind, now)
    local = (now or datetime.now(NY))
    if local.tzinfo is None:
        local = local.replace(tzinfo=NY)
    else:
        local = local.astimezone(NY)
    print(f"ny_schedule_gate kind={args.kind} run={str(run).lower()} now_ny={local.isoformat()}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(f"run={'true' if run else 'false'}\n")
            fh.write(f"now_ny={local.isoformat()}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
