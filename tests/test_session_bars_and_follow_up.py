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

from stage_pipeline.follow_up import (  # noqa: E402
    compute_max_r_reached,
    decide_close,
    decide_close_from_bars,
)
from stage_pipeline.yahoo_fetch import filter_session_complete_bars  # noqa: E402
from stage_pipeline.run_stages import in_recommendation_window  # noqa: E402

NY = ZoneInfo("America/New_York")


def _bar(h, m, close=100.0, vol=1000.0, high=None, low=None):
    return Bar(
        ts=datetime(2026, 12, 18, h, m, tzinfo=NY),
        open=close,
        high=close + 0.5 if high is None else high,
        low=close - 0.5 if low is None else low,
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


class TestDecideCloseFromBars(unittest.TestCase):
    def test_stop_hit_then_price_recovered_before_run_still_loss(self):
        """Wick through stop earlier in the window counts even if last close recovered."""
        now = datetime(2026, 12, 18, 11, 30, tzinfo=NY)
        bars = [
            _bar(10, 0, close=100.0, high=100.5, low=99.5),
            _bar(10, 15, close=98.5, high=99.0, low=97.0),  # low <= stop 98
            _bar(11, 0, close=101.0, high=101.5, low=100.0),  # recovered
        ]
        out, reason, hit_ts = decide_close_from_bars(
            side="long",
            bars=bars,
            stop_loss=98.0,
            target_3r=110.0,
            expiry=None,
            now=now,
        )
        self.assertEqual(out, "loss")
        self.assertEqual(reason, "stock_stop")
        self.assertEqual(hit_ts, bars[1].ts)

    def test_stop_and_target_same_bar_counts_as_loss(self):
        now = datetime(2026, 12, 18, 11, 30, tzinfo=NY)
        bars = [
            _bar(10, 0, close=100.0, high=100.2, low=99.8),
            _bar(10, 20, close=100.0, high=111.0, low=97.0),  # both 3R and stop
        ]
        out, reason, hit_ts = decide_close_from_bars(
            side="long",
            bars=bars,
            stop_loss=98.0,
            target_3r=110.0,
            expiry=None,
            now=now,
        )
        self.assertEqual(out, "loss")
        self.assertEqual(reason, "stock_stop")
        self.assertEqual(hit_ts, bars[1].ts)

    def test_max_r_reached_even_when_still_open(self):
        bars = [
            _bar(10, 0, close=100.0, high=100.5, low=99.5),
            _bar(10, 10, close=102.0, high=102.5, low=101.0),  # touches 1R=102
            _bar(10, 20, close=103.5, high=104.0, low=103.0),  # touches 2R=104
        ]
        # stop far below; 3R at 106 not hit → stay open
        out, reason, _ = decide_close_from_bars(
            side="long",
            bars=bars,
            stop_loss=90.0,
            target_3r=106.0,
            expiry=None,
            now=datetime(2026, 12, 18, 11, 0, tzinfo=NY),
        )
        self.assertIsNone(out)
        self.assertIsNone(reason)
        self.assertEqual(
            compute_max_r_reached(side="long", bars=bars, targets=[102.0, 104.0, 106.0]),
            2,
        )


if __name__ == "__main__":
    unittest.main()
