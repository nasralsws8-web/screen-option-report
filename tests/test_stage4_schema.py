"""Stage4 schema: trading_active + inactive_reason (+ Yahoo quote timing)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from tracking.log import log_recommendation
from tracking.rows import DEFAULT_INACTIVE_REASON, build_row

SIGNAL = "NVDA:2026-11-10T10:15:00-05:00"
WHEN = "2026-11-10T10:15:00-05:00"


class TestStage4TradingActive(unittest.TestCase):
    def test_build_row_defaults_inactive_under_sharia_lock(self):
        row = build_row(
            signal_id=SIGNAL,
            signal_time=WHEN,
            spot=190.5,
            bid=2.10,
            ask=2.20,
            premium_quality="market",
            logged_at=WHEN,
        )
        self.assertFalse(row["trading_active"])
        self.assertEqual(row["inactive_reason"], DEFAULT_INACTIVE_REASON)

    def test_build_row_accepts_explicit_inactive_reason(self):
        row = build_row(
            signal_id=SIGNAL,
            signal_time=WHEN,
            spot=190,
            bid=2.1,
            ask=2.2,
            logged_at=WHEN,
            trading_active=False,
            inactive_reason="pending_sharia_specialist_ruling",
            stock_quote_time=WHEN,
            stock_quote_age_minutes=12.25,
            option_last_trade_time="2026-11-10T10:00:00-05:00",
            option_last_trade_age_minutes=15.0,
        )
        self.assertFalse(row["trading_active"])
        self.assertEqual(row["inactive_reason"], "pending_sharia_specialist_ruling")
        self.assertTrue(row["stock_quote_time"].endswith("-05:00"))
        self.assertEqual(row["stock_quote_age_minutes"], 12.25)
        self.assertEqual(row["option_last_trade_age_minutes"], 15.0)
        self.assertIsNone(row["option_last_trade_missing_reason"])

    def test_missing_option_last_trade_keeps_none_with_reason(self):
        row = build_row(
            signal_id=SIGNAL,
            signal_time=WHEN,
            spot=190,
            bid=2.1,
            ask=2.2,
            logged_at=WHEN,
            trading_active=False,
            inactive_reason="pending_sharia_specialist_ruling",
            option_last_trade_time=None,
            option_last_trade_age_minutes=None,
            option_last_trade_missing_reason="lastTradeDate_missing",
        )
        self.assertIsNone(row["option_last_trade_time"])
        self.assertIsNone(row["option_last_trade_age_minutes"])
        self.assertEqual(row["option_last_trade_missing_reason"], "lastTradeDate_missing")

    def test_active_row_rejects_inactive_reason(self):
        with self.assertRaises(ValueError):
            build_row(
                signal_id=SIGNAL,
                signal_time=WHEN,
                spot=190,
                bid=2.1,
                ask=2.2,
                logged_at=WHEN,
                trading_active=True,
                inactive_reason="should_not_mix",
            )

    def test_log_recommendation_persists_inactive_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "tracking.jsonl")
            row = log_recommendation(
                path,
                signal_id=SIGNAL,
                signal_time=WHEN,
                spot=190.5,
                bid=2.10,
                ask=2.20,
                premium_quality="market",
                logged_at=WHEN,
                trading_active=False,
                inactive_reason="pending_sharia_specialist_ruling",
                stock_quote_time=WHEN,
                stock_quote_age_minutes=4,
                option_last_trade_time=WHEN,
                option_last_trade_age_minutes=18.5,
            )
            self.assertFalse(row["trading_active"])
            self.assertEqual(row["inactive_reason"], "pending_sharia_specialist_ruling")
            with open(path, encoding="utf-8") as handle:
                saved = json.loads(handle.read().strip())
            self.assertFalse(saved["trading_active"])
            self.assertEqual(saved["inactive_reason"], "pending_sharia_specialist_ruling")
            self.assertEqual(saved["stock_quote_age_minutes"], 4.0)
            self.assertEqual(saved["option_last_trade_age_minutes"], 18.5)


if __name__ == "__main__":
    unittest.main()
