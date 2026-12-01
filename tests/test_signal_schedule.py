"""America/New_York schedule — DST summer vs winter."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SIGNAL_DIR = Path(__file__).resolve().parents[1] / "signal"
sys.path.insert(0, str(SIGNAL_DIR))

from schedule import (  # noqa: E402
    should_run_eod,
    should_run_full_scan,
    should_run_price_update,
    to_ny,
)

NY = ZoneInfo("America/New_York")


def ny(y, m, d, hh, mm):
    return datetime(y, m, d, hh, mm, tzinfo=NY)


class TestScheduleDST(unittest.TestCase):
    def test_summer_edt_first_hour_5min(self):
        # 2026-07-15 is EDT (UTC-4)
        self.assertTrue(should_run_full_scan(ny(2026, 7, 15, 9, 0)))
        self.assertTrue(should_run_full_scan(ny(2026, 7, 15, 9, 5)))
        self.assertFalse(should_run_full_scan(ny(2026, 7, 15, 9, 7)))
        self.assertEqual(to_ny(ny(2026, 7, 15, 9, 0)).utcoffset().total_seconds(), -4 * 3600)

    def test_winter_est_first_hour_not_premarket(self):
        # 2026-11-03 is EST (UTC-5) — old UTC cron */5 13 fired at 8:xx ET; must be false
        self.assertFalse(should_run_full_scan(ny(2026, 11, 3, 8, 5)))
        self.assertTrue(should_run_full_scan(ny(2026, 11, 3, 9, 5)))
        self.assertEqual(to_ny(ny(2026, 11, 3, 9, 5)).utcoffset().total_seconds(), -5 * 3600)

    def test_session_15min_grid(self):
        self.assertTrue(should_run_full_scan(ny(2026, 11, 3, 10, 0)))
        self.assertTrue(should_run_full_scan(ny(2026, 11, 3, 10, 15)))
        self.assertFalse(should_run_full_scan(ny(2026, 11, 3, 10, 5)))
        self.assertTrue(should_run_full_scan(ny(2026, 11, 3, 16, 0)))

    def test_price_update_window(self):
        self.assertFalse(should_run_price_update(ny(2026, 11, 3, 9, 30)))
        self.assertTrue(should_run_price_update(ny(2026, 11, 3, 10, 5)))
        self.assertTrue(should_run_price_update(ny(2026, 11, 3, 16, 0)))
        self.assertFalse(should_run_price_update(ny(2026, 11, 3, 16, 5)))

    def test_weekend_off(self):
        # Saturday
        self.assertFalse(should_run_full_scan(ny(2026, 11, 7, 10, 0)))
        self.assertFalse(should_run_price_update(ny(2026, 11, 7, 10, 0)))

    def test_eod_times(self):
        self.assertTrue(should_run_eod(ny(2026, 11, 3, 16, 30)))
        self.assertTrue(should_run_eod(ny(2026, 11, 3, 17, 30)))
        self.assertFalse(should_run_eod(ny(2026, 11, 3, 16, 0)))


if __name__ == "__main__":
    unittest.main()
