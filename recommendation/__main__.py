"""Run Stage3 fixtures → JSONL (numbers only; trading inactive)."""

import sys

from .build import results_to_jsonl, run_fixtures

if __name__ == "__main__":
    rows = run_fixtures()
    if not rows:
        print(
            "no Stage3 recommendations from fixtures "
            "(need passed Stage2 + spot/vwap with sufficient |spot−vwap|)",
            file=sys.stderr,
        )
        sys.exit(2)
    print(results_to_jsonl(rows), end="")
