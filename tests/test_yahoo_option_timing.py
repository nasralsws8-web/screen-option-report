"""Option lastTradeDate timing — never substitute wall-clock for missing stamps."""

from __future__ import annotations

import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from stage_pipeline.yahoo_fetch import (
    REASON_LAST_TRADE_MISSING,
    option_candidates_from_chain,
    option_timing_from_candidates,
    parse_option_last_trade,
)

NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 18, 10, 30, tzinfo=NY)


class _FakeFrame:
    """Minimal stand-in for a Yahoo option chain DataFrame."""

    def __init__(self, rows):
        self._rows = list(rows)
        self.empty = not self._rows

    def iterrows(self):
        for i, row in enumerate(self._rows):
            yield i, row


class TestParseOptionLastTrade(unittest.TestCase):
    def test_parses_datetime_and_age(self):
        raw = datetime(2026, 12, 18, 10, 15, tzinfo=NY)
        iso, age, reason = parse_option_last_trade(raw, now=NOW)
        self.assertIsNone(reason)
        self.assertIn("2026-12-18T10:15:00", iso)
        self.assertAlmostEqual(age, 15.0, places=1)

    def test_missing_is_none_with_reason_not_now(self):
        iso, age, reason = parse_option_last_trade(None, now=NOW)
        self.assertIsNone(iso)
        self.assertIsNone(age)
        self.assertEqual(reason, REASON_LAST_TRADE_MISSING)
        # Must never invent the run clock.
        self.assertNotEqual(iso, NOW.isoformat())

    def test_empty_string_is_missing(self):
        iso, age, reason = parse_option_last_trade("", now=NOW)
        self.assertIsNone(iso)
        self.assertIsNone(age)
        self.assertEqual(reason, REASON_LAST_TRADE_MISSING)


class TestOptionCandidatesTiming(unittest.TestCase):
    def test_chain_rows_carry_per_contract_timing(self):
        calls = _FakeFrame(
            [
                {
                    "contractSymbol": "AAPL261224C00190000",
                    "strike": 190,
                    "bid": 2.0,
                    "ask": 2.2,
                    "volume": 100,
                    "openInterest": 800,
                    "lastTradeDate": datetime(2026, 12, 18, 10, 0, tzinfo=NY),
                },
                {
                    "contractSymbol": "AAPL261224C00195000",
                    "strike": 195,
                    "bid": 1.5,
                    "ask": 1.7,
                    "volume": 50,
                    "openInterest": 600,
                    "lastTradeDate": None,
                },
            ]
        )
        puts = _FakeFrame([])
        cands = option_candidates_from_chain(
            "AAPL",
            calls,
            puts,
            underlying_price=190.0,
            expiry="2026-12-24",
            now=NOW,
        )
        self.assertEqual(len(cands), 2)
        with_time = next(c for c in cands if c["strike"] == 190)
        missing = next(c for c in cands if c["strike"] == 195)
        self.assertIsNotNone(with_time["option_last_trade_time"])
        self.assertAlmostEqual(with_time["option_last_trade_age_minutes"], 30.0, places=1)
        self.assertIsNone(with_time["option_last_trade_missing_reason"])
        self.assertIsNone(missing["option_last_trade_time"])
        self.assertIsNone(missing["option_last_trade_age_minutes"])
        self.assertEqual(
            missing["option_last_trade_missing_reason"], REASON_LAST_TRADE_MISSING
        )

    def test_option_timing_lookup_for_selected_symbol(self):
        cands = [
            {
                "option_symbol": "AAA",
                "option_last_trade_time": "2026-12-18T10:00:00-05:00",
                "option_last_trade_age_minutes": 20.0,
                "option_last_trade_missing_reason": None,
            }
        ]
        got = option_timing_from_candidates(cands, "AAA")
        self.assertEqual(got["option_last_trade_age_minutes"], 20.0)
        missing = option_timing_from_candidates(cands, "BBB")
        self.assertIsNone(missing["option_last_trade_time"])
        self.assertEqual(
            missing["option_last_trade_missing_reason"],
            "selected_candidate_timing_unavailable",
        )


if __name__ == "__main__":
    unittest.main()
