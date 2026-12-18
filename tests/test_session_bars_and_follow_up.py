"""Session bar filter, incomplete candle drop, and close decision helpers."""

from __future__ import annotations

import sys
import unittest
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

SIGNAL_DIR = Path(__file__).resolve().parents[1] / "signal"
sys.path.insert(0, str(SIGNAL_DIR))

from vwap_signal import Bar  # noqa: E402

from stage_pipeline.follow_up import (  # noqa: E402
    bars_since,
    compute_exit_bid_lag,
    compute_max_r_reached,
    decide_close,
    decide_close_from_bars,
    follow_up_scan_cursor,
)
from stage_pipeline.nyse_calendar import (  # noqa: E402
    in_recommendation_window,
    is_holiday,
    is_trading_day,
    recommendation_window_end,
    session_close_time,
    should_run_follow_up,
)
from stage_pipeline.yahoo_fetch import filter_session_complete_bars  # noqa: E402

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

    def test_dec_24_2026_early_close_window_and_holiday(self):
        """NYSE: Thu Dec 24, 2026 early close 1:00 PM; Fri Dec 25 holiday."""
        day = date(2026, 12, 24)
        self.assertTrue(is_trading_day(day))
        self.assertEqual(session_close_time(day), time(13, 0))
        self.assertEqual(recommendation_window_end(day), time(12, 45))
        self.assertTrue(
            in_recommendation_window(datetime(2026, 12, 24, 12, 45, tzinfo=NY))
        )
        self.assertFalse(
            in_recommendation_window(datetime(2026, 12, 24, 12, 46, tzinfo=NY))
        )
        # Regular 15:45 end does not apply on early-close day.
        self.assertFalse(
            in_recommendation_window(datetime(2026, 12, 24, 15, 45, tzinfo=NY))
        )
        self.assertTrue(should_run_follow_up(datetime(2026, 12, 24, 11, 0, tzinfo=NY)))

        xmas = date(2026, 12, 25)
        self.assertTrue(is_holiday(xmas))
        self.assertFalse(is_trading_day(xmas))
        self.assertIsNone(session_close_time(xmas))
        self.assertFalse(
            in_recommendation_window(datetime(2026, 12, 25, 10, 0, tzinfo=NY))
        )
        self.assertFalse(
            should_run_follow_up(datetime(2026, 12, 25, 10, 0, tzinfo=NY))
        )

    def test_expiry_last_run_uses_early_close_threshold(self):
        """On Dec 24 expiry, close after 12:45 (not 15:45)."""
        now_early = datetime(2026, 12, 24, 12, 50, tzinfo=NY)
        out, reason, _ = decide_close_from_bars(
            side="long",
            bars=[_bar(11, 0, close=100.0, high=100.2, low=99.8)],
            stop_loss=90.0,
            target_3r=120.0,
            expiry=date(2026, 12, 24),
            now=now_early,
        )
        self.assertEqual(out, "expired")
        self.assertEqual(reason, "expiry_day_last_run")

        now_before = datetime(2026, 12, 24, 12, 40, tzinfo=NY)
        out2, reason2, _ = decide_close_from_bars(
            side="long",
            bars=[_bar(11, 0, close=100.0, high=100.2, low=99.8)],
            stop_loss=90.0,
            target_3r=120.0,
            expiry=date(2026, 12, 24),
            now=now_before,
        )
        self.assertIsNone(out2)
        self.assertIsNone(reason2)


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

    def test_observation_minute_bar_not_skipped_after_incomplete_drop(self):
        """Repro: obs 10:30:20 dropped incomplete 10:30; later run must still see stop."""
        stop = 98.0
        target_3r = 110.0
        # First follow-up at 10:30:20 — only completed bars through 10:29.
        first_now = datetime(2026, 12, 18, 10, 30, 20, tzinfo=NY)
        early_bars = [
            _bar(10, 28, close=100.0, high=100.2, low=99.8),
            _bar(10, 29, close=100.0, high=100.1, low=99.9),
        ]
        signal_time = datetime(2026, 12, 18, 10, 20, 5, tzinfo=NY)
        cursor, inclusive = follow_up_scan_cursor(
            {"signal_time": signal_time.isoformat()},
            {"signal_time": signal_time.isoformat()},
        )
        scanned = bars_since(
            early_bars, since=cursor, until=first_now, inclusive_start=inclusive
        )
        self.assertEqual([b.ts.minute for b in scanned], [28, 29])
        last_scanned = scanned[-1].ts  # 10:29 — persisted as last_bar_scanned_ts

        # Later run: 10:30 completed (stop) then 10:40 hits 3R.
        later_now = datetime(2026, 12, 18, 10, 45, 0, tzinfo=NY)
        later_bars = early_bars + [
            _bar(10, 30, close=97.5, high=99.0, low=97.0),  # stop
            _bar(10, 40, close=111.0, high=111.5, low=110.0),  # 3R after stop
        ]
        cursor2, inclusive2 = follow_up_scan_cursor(
            {"last_bar_scanned_ts": last_scanned.isoformat()},
            {"signal_time": signal_time.isoformat()},
        )
        self.assertFalse(inclusive2)
        window = bars_since(
            later_bars, since=cursor2, until=later_now, inclusive_start=inclusive2
        )
        self.assertEqual(
            [(b.ts.hour, b.ts.minute) for b in window],
            [(10, 30), (10, 40)],
        )
        out, reason, hit_ts = decide_close_from_bars(
            side="long",
            bars=window,
            stop_loss=stop,
            target_3r=target_3r,
            expiry=None,
            now=later_now,
        )
        self.assertEqual(out, "loss")
        self.assertEqual(reason, "stock_stop")
        self.assertEqual(hit_ts, window[0].ts)

        # Old bug: exclusive since observed_at 10:30:20 would skip the 10:30 bar → win.
        buggy = bars_since(
            later_bars,
            since=first_now,
            until=later_now,
            inclusive_start=False,
        )
        bad_out, bad_reason, _ = decide_close_from_bars(
            side="long",
            bars=buggy,
            stop_loss=stop,
            target_3r=target_3r,
            expiry=None,
            now=later_now,
        )
        self.assertEqual(bad_out, "win")
        self.assertEqual(bad_reason, "stock_target_3r")

    def test_max_r_capped_at_loss_close_bar_ignores_later_3r(self):
        """Repro: stop 10:30 then 3R at 10:40 → loss; max_r must not become 3."""
        now = datetime(2026, 12, 18, 10, 45, 0, tzinfo=NY)
        targets = [102.0, 104.0, 110.0]
        bars = [
            _bar(10, 20, close=100.0, high=100.5, low=99.5),
            _bar(10, 25, close=102.0, high=102.5, low=101.5),  # 1R before stop
            _bar(10, 30, close=97.5, high=99.0, low=97.0),  # stop (loss close)
            _bar(10, 40, close=111.0, high=111.5, low=110.0),  # 3R after close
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
        self.assertEqual(hit_ts, bars[2].ts)
        max_r = compute_max_r_reached(
            side="long",
            bars=bars,
            targets=targets,
            through_ts=hit_ts,
            skip_targets_on_through_bar=True,
        )
        self.assertEqual(max_r, 1)
        # Uncapped (old bug) would report 3 from the 10:40 bar.
        self.assertEqual(
            compute_max_r_reached(side="long", bars=bars, targets=targets),
            3,
        )

    def test_exit_bid_lag_flags_delayed_when_over_five_minutes(self):
        hit = datetime(2026, 12, 18, 10, 30, tzinfo=NY)
        observed = datetime(2026, 12, 18, 10, 38, tzinfo=NY)  # 8 minutes later
        lag, delayed = compute_exit_bid_lag(
            bid_observed_at=observed, level_hit_at=hit
        )
        self.assertEqual(lag, 8.0)
        self.assertTrue(delayed)
        lag2, delayed2 = compute_exit_bid_lag(
            bid_observed_at=datetime(2026, 12, 18, 10, 33, tzinfo=NY),
            level_hit_at=hit,
        )
        self.assertEqual(lag2, 3.0)
        self.assertFalse(delayed2)
        lag3, delayed3 = compute_exit_bid_lag(
            bid_observed_at=observed, level_hit_at=None
        )
        self.assertIsNone(lag3)
        self.assertFalse(delayed3)


if __name__ == "__main__":
    unittest.main()
