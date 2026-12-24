"""NYSE-calendar session gate for the experimental stage pipeline workflow.

Used by run_stage_pipeline.yml for BOTH scheduled and workflow_dispatch runs
(an external scheduler triggers workflow_dispatch). Skips weekends, NYSE
holidays and runs after that day's close (+ late tolerance), so early-close
days stop at 13:00 + tolerance. Timing only: no strategy change.

Stdlib only: it runs before ``pip install``.
"""

from __future__ import annotations

import argparse
import os
from datetime import datetime, time, timedelta
from typing import Optional

from stage_pipeline.nyse_calendar import MARKET_TZ, session_close_time

SESSION_GATE_START = time(9, 0)
LATE_TOLERANCE_MINUTES = 10


def _to_ny(now: Optional[datetime]) -> datetime:
    if now is None:
        return datetime.now(MARKET_TZ)
    if now.tzinfo is None:
        return now.replace(tzinfo=MARKET_TZ)
    return now.astimezone(MARKET_TZ)


def should_run(now: Optional[datetime] = None) -> bool:
    local = _to_ny(now)
    close = session_close_time(local.date())
    if close is None:  # weekend or NYSE holiday
        return False
    start = datetime.combine(local.date(), SESSION_GATE_START, tzinfo=MARKET_TZ)
    end = datetime.combine(local.date(), close, tzinfo=MARKET_TZ) + timedelta(
        minutes=LATE_TOLERANCE_MINUTES
    )
    return start <= local <= end


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--now", default=None, help="ISO-8601 override")
    args = p.parse_args(argv)
    now = _to_ny(datetime.fromisoformat(args.now) if args.now else None)
    run = should_run(now)
    print(f"stage_session_gate run={str(run).lower()} now_ny={now.isoformat()}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(f"run={'true' if run else 'false'}\n")
            fh.write(f"now_ny={now.isoformat()}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
