"""Run fixture Stage1+Stage2 → Stage3 JSONL (numbers only; trading inactive).

Exits non-zero with an explicit missing-field report when Stage1 fixtures
lack spot/stock_stop/vwap required for variable reward:risk.
"""

import sys

from contract.select import load_stage1_fixtures
from recommendation.plan import inspect_stock_levels

from .build import results_to_jsonl, run_fixtures

if __name__ == "__main__":
    rows = run_fixtures()
    if rows:
        print(results_to_jsonl(rows), end="")
        sys.exit(0)

    # Explain why nothing was emitted (Stage1 stock-level gap).
    sample = load_stage1_fixtures()[:1]
    vwap = sample[0].vwap if sample else None
    gap = inspect_stock_levels(spot=None, stock_stop=None, vwap=vwap)
    print(gap.message(), file=sys.stderr)
    sys.exit(2)
