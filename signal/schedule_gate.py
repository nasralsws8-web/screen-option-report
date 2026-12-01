#!/usr/bin/env python3
"""CLI soft gate: session hours in America/New_York (delay-tolerant, no exact minute)."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

_SIGNAL_DIR = Path(__file__).resolve().parent
if str(_SIGNAL_DIR) not in sys.path:
    sys.path.insert(0, str(_SIGNAL_DIR))

from schedule import ScanKind, describe, should_run  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="America/New_York session-hours gate (tolerates late Actions starts)"
    )
    p.add_argument(
        "--kind",
        choices=[k.value for k in ScanKind],
        required=True,
        help="Which workflow slot to evaluate",
    )
    p.add_argument(
        "--now",
        default=None,
        help="Optional ISO-8601 timestamp override (for testing)",
    )
    p.add_argument(
        "--github-output",
        action="store_true",
        help="Append run=true|false to $GITHUB_OUTPUT",
    )
    p.add_argument(
        "--fail-if-skip",
        action="store_true",
        help="Exit 1 when outside the NY session window (default: exit 0 always)",
    )
    args = p.parse_args(argv)

    now = datetime.fromisoformat(args.now) if args.now else None
    run = should_run(args.kind, now)
    info = describe(now)
    print(
        f"schedule_gate kind={args.kind} run={str(run).lower()} "
        f"now_ny={info['now_ny']} late_tol={info['late_tolerance_minutes']}m"
    )

    if args.github_output:
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a", encoding="utf-8") as fh:
                fh.write(f"run={'true' if run else 'false'}\n")
                fh.write(f"now_ny={info['now_ny']}\n")

    if args.fail_if_skip and not run:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
