"""America/New_York schedule — session hours + late-start tolerance (no exact minute)."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SIGNAL_DIR = Path(__file__).resolve().parents[1] / "signal"
sys.path.insert(0, str(SIGNAL_DIR))

from schedule import (  # noqa: E402
    LATE_TOLERANCE_MINUTES,
    should_run_eod,
    should_run_full_scan,
    should_run_price_update,
    to_ny,
)

NY = ZoneInfo("America/New_York")


def ny(y, m, d, hh, mm):
    return datetime(y, m, d, hh, mm, tzinfo=NY)


class TestScheduleDST(unittest.TestCase):
    def test_summer_edt_session(self):
        # 2026-07-15 is EDT (UTC-4)
        self.assertTrue(should_run_full_scan(ny(2026, 7, 15, 9, 0)))
        self.assertTrue(should_run_full_scan(ny(2026, 7, 15, 9, 7)))  # off-grid OK
        self.assertEqual(to_ny(ny(2026, 7, 15, 9, 0)).utcoffset().total_seconds(), -4 * 3600)

    def test_winter_est_first_hour_not_premarket(self):
        # 2026-11-03 is EST (UTC-5) — premarket must stay off
        self.assertFalse(should_run_full_scan(ny(2026, 11, 3, 8, 5)))
        self.assertTrue(should_run_full_scan(ny(2026, 11, 3, 9, 5)))
        self.assertEqual(to_ny(ny(2026, 11, 3, 9, 5)).utcoffset().total_seconds(), -5 * 3600)

    def test_session_hours_not_exact_minute(self):
        # Formerly cancelled by minute % 15 == 0 — must run now
        self.assertTrue(should_run_full_scan(ny(2026, 11, 3, 10, 0)))
        self.assertTrue(should_run_full_scan(ny(2026, 11, 3, 10, 5)))
        self.assertTrue(should_run_full_scan(ny(2026, 11, 3, 10, 18)))
        self.assertTrue(should_run_full_scan(ny(2026, 11, 3, 16, 0)))

    def test_price_update_window(self):
        self.assertFalse(should_run_price_update(ny(2026, 11, 3, 9, 30)))
        self.assertTrue(should_run_price_update(ny(2026, 11, 3, 10, 5)))
        self.assertTrue(should_run_price_update(ny(2026, 11, 3, 16, 0)))
        # 5 minutes after close still within late tolerance
        self.assertTrue(should_run_price_update(ny(2026, 11, 3, 16, 5)))
        self.assertFalse(should_run_price_update(ny(2026, 11, 3, 16, 15)))

    def test_weekend_off(self):
        self.assertFalse(should_run_full_scan(ny(2026, 11, 7, 10, 0)))
        self.assertFalse(should_run_price_update(ny(2026, 11, 7, 10, 0)))

    def test_eod_times(self):
        self.assertTrue(should_run_eod(ny(2026, 11, 3, 16, 30)))
        self.assertTrue(should_run_eod(ny(2026, 11, 3, 17, 30)))
        self.assertFalse(should_run_eod(ny(2026, 11, 3, 16, 0)))


class TestLateStartNotCancelled(unittest.TestCase):
    """GitHub Actions often starts 1–10 minutes after the cron minute."""

    def test_full_scan_1_to_10_minutes_late(self):
        # Nominal */5 at 09:30 → delayed starts 09:31 … 09:40 must still pass
        for delay in range(1, 11):
            mm = 30 + delay
            hh, mm = (9 + mm // 60, mm % 60)
            self.assertTrue(
                should_run_full_scan(ny(2026, 11, 3, hh, mm)),
                msg=f"full_scan delayed to {hh:02d}:{mm:02d} cancelled",
            )

    def test_mid_session_off_grid_delay(self):
        # User bug examples: 9:32 and 10:18 were cancelled by minute%N
        self.assertTrue(should_run_full_scan(ny(2026, 11, 3, 9, 32)))
        self.assertTrue(should_run_full_scan(ny(2026, 11, 3, 10, 18)))
        self.assertEqual(LATE_TOLERANCE_MINUTES, 10)

    def test_eod_up_to_10_minutes_late(self):
        self.assertTrue(should_run_eod(ny(2026, 11, 3, 16, 37)))  # 7 min late
        self.assertTrue(should_run_eod(ny(2026, 11, 3, 16, 40)))  # 10 min late
        self.assertFalse(should_run_eod(ny(2026, 11, 3, 16, 41)))  # beyond tolerance


if __name__ == "__main__":
    unittest.main()
