#!/usr/bin/env python3
"""CLI gate for GitHub Actions / VPS: exit 0 and print run=true|false in NY time."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

# Allow `python signal/schedule_gate.py` without installing a package.
_SIGNAL_DIR = Path(__file__).resolve().parent
if str(_SIGNAL_DIR) not in sys.path:
    sys.path.insert(0, str(_SIGNAL_DIR))

from schedule import ScanKind, describe, should_run, to_ny  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="America/New_York schedule gate")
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
        help="Exit 1 when outside the NY window (default: exit 0 always)",
    )
    args = p.parse_args(argv)

    now = datetime.fromisoformat(args.now) if args.now else None
    run = should_run(args.kind, now)
    info = describe(now)
    print(f"schedule_gate kind={args.kind} run={str(run).lower()} now_ny={info['now_ny']}")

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
