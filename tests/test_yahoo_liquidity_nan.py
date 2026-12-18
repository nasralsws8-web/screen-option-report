"""NaN volume/OI must become None so Stage2 liquidity rejects unknowns."""

from __future__ import annotations

import math
import unittest

from contract.gates import FAIL_LIQUIDITY_TOO_LOW, evaluate_candidate
from contract.models import GateLimits, OptionCandidate
from stage_pipeline.yahoo_fetch import _clean_num, option_candidates_from_chain


class _FakeFrame:
    def __init__(self, rows):
        self._rows = list(rows)
        self.empty = not self._rows

    def iterrows(self):
        for i, row in enumerate(self._rows):
            yield i, row


class TestLiquidityNaN(unittest.TestCase):
    def test_clean_num_maps_nan_to_none(self):
        self.assertIsNone(_clean_num(float("nan")))
        self.assertIsNone(_clean_num(math.nan))
        self.assertEqual(_clean_num(12.5), 12.5)

    def test_nan_oi_and_volume_become_none_and_fail_liquidity(self):
        calls = _FakeFrame(
            [
                {
                    "contractSymbol": "AAPL261224C00190000",
                    "strike": 190,
                    "bid": 2.0,
                    "ask": 2.1,
                    "volume": float("nan"),
                    "openInterest": float("nan"),
                    "lastTradeDate": None,
                }
            ]
        )
        cands = option_candidates_from_chain(
            "AAPL",
            calls,
            _FakeFrame([]),
            underlying_price=190.0,
            expiry="2026-12-24",
        )
        self.assertEqual(len(cands), 1)
        self.assertIsNone(cands[0]["volume"])
        self.assertIsNone(cands[0]["open_interest"])
        # float('nan') < 500 is False — would wrongly pass; None → liq 0 → fail.
        self.assertFalse(float("nan") < 500)
        cand = OptionCandidate.from_dict(cands[0])
        ok, reason = evaluate_candidate(
            cand, GateLimits(), asof=__import__("datetime").date(2026, 12, 18)
        )
        self.assertFalse(ok)
        self.assertEqual(reason, FAIL_LIQUIDITY_TOO_LOW)


if __name__ == "__main__":
    unittest.main()
