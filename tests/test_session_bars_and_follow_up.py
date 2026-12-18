"""Session bar filter, incomplete candle drop, and close decision helpers."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

SIGNAL_DIR = Path(__file__).resolve().parents[1] / "signal"
sys.path.insert(0, str(SIGNAL_DIR))

from vwap_signal import Bar  # noqa: E402

from stage_pipeline.follow_up import decide_close  # noqa: E402
from stage_pipeline.yahoo_fetch import filter_session_complete_bars  # noqa: E402
from stage_pipeline.run_stages import in_recommendation_window  # noqa: E402

NY = ZoneInfo("America/New_York")


def _bar(h, m, close=100.0, vol=1000.0):
    return Bar(
        ts=datetime(2026, 12, 18, h, m, tzinfo=NY),
        open=close,
        high=close + 0.5,
        low=close - 0.5,
        close=close,
        volume=vol,
    )


class TestSessionBars(unittest.TestCase):
    def test_drops_other_days_preopen_and_incomplete_minute(self):
        now = datetime(2026, 12, 18, 10, 15, 30, tzinfo=NY)
        bars = [
            Bar(
                ts=datetime(2026, 12, 17, 15, 0, tzinfo=NY),
                open=1,
                high=1,
                low=1,
                close=1,
                volume=1,
            ),
            _bar(9, 29),
            _bar(9, 30),
            _bar(10, 14),
            _bar(10, 15),  # incomplete current minute
        ]
        out = filter_session_complete_bars(bars, now=now)
        stamps = [(b.ts.hour, b.ts.minute) for b in out]
        self.assertEqual(stamps, [(9, 30), (10, 14)])


class TestWindow(unittest.TestCase):
    def test_recommendation_window(self):
        self.assertFalse(
            in_recommendation_window(datetime(2026, 12, 18, 9, 34, tzinfo=NY))
        )
        self.assertTrue(
            in_recommendation_window(datetime(2026, 12, 18, 9, 35, tzinfo=NY))
        )
        self.assertTrue(
            in_recommendation_window(datetime(2026, 12, 18, 15, 45, tzinfo=NY))
        )
        self.assertFalse(
            in_recommendation_window(datetime(2026, 12, 18, 15, 46, tzinfo=NY))
        )


class TestDecideClose(unittest.TestCase):
    def test_long_stop_and_target(self):
        now = datetime(2026, 12, 18, 11, 0, tzinfo=NY)
        self.assertEqual(
            decide_close(
                side="long",
                spot=98,
                stop_loss=99,
                target_3r=110,
                expiry=None,
                now=now,
            ),
            ("loss", "stock_stop"),
        )
        self.assertEqual(
            decide_close(
                side="long",
                spot=111,
                stop_loss=99,
                target_3r=110,
                expiry=None,
                now=now,
            ),
            ("win", "stock_target_3r"),
        )

    def test_expiry_day_last_run(self):
        now = datetime(2026, 12, 18, 15, 50, tzinfo=NY)
        out, reason = decide_close(
            side="long",
            spot=100,
            stop_loss=90,
            target_3r=120,
            expiry=now.date(),
            now=now,
        )
        self.assertEqual(out, "expired")
        self.assertEqual(reason, "expiry_day_last_run")


if __name__ == "__main__":
    unittest.main()
