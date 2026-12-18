"""VWAP+volume signals and Stage1Signal pipeline — no look-ahead."""

from __future__ import annotations

import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

SIGNAL_DIR = Path(__file__).resolve().parents[1] / "signal"
sys.path.insert(0, str(SIGNAL_DIR))

from aaoifi import ActivityInput, FinancialRatios  # noqa: E402
from pipeline import build_stage1_signal  # noqa: E402
from vwap_signal import (  # noqa: E402
    Bar,
    SignalSide,
    bars_as_of,
    stock_r_distance,
    stock_targets_from_vwap,
    vwap_volume_signal,
)

NY = ZoneInfo("America/New_York")


def bar(ts, close, volume, high=None, low=None, open_=None):
    h = high if high is not None else close
    l = low if low is not None else close
    o = open_ if open_ is not None else close
    return Bar(ts=ts, open=o, high=h, low=l, close=close, volume=volume)


def clean_activity():
    return ActivityInput("TEST", sector="Technology", industry="Software")


def clean_ratios():
    return FinancialRatios(
        as_of=date(2026, 6, 30),
        market_cap=100.0,
        total_debt=10.0,
        interest_bearing_securities=5.0,
        impermissible_income=1.0,
        total_revenue=80.0,
    )


class TestNoLookahead(unittest.TestCase):
    def test_bars_as_of_drops_future(self):
        t0 = datetime(2026, 11, 3, 10, 0, tzinfo=NY)
        bars = [
            bar(t0, 100, 1000),
            bar(t0 + timedelta(minutes=5), 101, 1000),
            bar(t0 + timedelta(minutes=10), 102, 1000),
        ]
        got = bars_as_of(bars, t0 + timedelta(minutes=5))
        self.assertEqual(len(got), 2)
        self.assertEqual(got[-1].close, 101)


class TestVwapVolume(unittest.TestCase):
    def _trend_bars(self, n=20, start=100.0, step=0.5, vol=1000.0):
        t0 = datetime(2026, 11, 3, 9, 30, tzinfo=NY)
        out = []
        px = start
        for i in range(n):
            px = start + step * i
            out.append(bar(t0 + timedelta(minutes=i), px, vol, high=px + 0.1, low=px - 0.1))
        return out

    def test_long_with_volume_confirm(self):
        bars = self._trend_bars(step=0.4)
        # Boost last bar volume above average.
        last = bars[-1]
        bars[-1] = bar(last.ts, last.close + 1.0, last.volume * 2, high=last.close + 1.1, low=last.close)
        sig_time = bars[-1].ts
        res = vwap_volume_signal(bars, sig_time, lookback=20, volume_confirm=1.0)
        self.assertEqual(res.signal.value, "long")
        self.assertNotEqual(res.strength.value, "none")
        self.assertIsNotNone(res.vwap)

    def test_future_bar_cannot_influence(self):
        bars = self._trend_bars(step=0.0, start=100.0)
        sig_time = bars[10].ts
        # Poison future bars with huge up-move + volume — must not flip signal.
        for i in range(11, 20):
            b = bars[i]
            bars[i] = bar(b.ts, 200.0, 50_000)
        res = vwap_volume_signal(bars, sig_time, lookback=20)
        # At flat 100 through sig_time, expect none or weak — not a 200-based long.
        self.assertNotEqual(res.price, 200.0)
        if res.vwap is not None:
            self.assertLess(res.vwap, 150.0)


class TestStockTargets(unittest.TestCase):
    def test_r_distance_is_abs(self):
        self.assertEqual(stock_r_distance(105.0, 100.0), 5.0)
        self.assertEqual(stock_r_distance(95.0, 100.0), 5.0)

    def test_long_targets_add_multiples_of_r(self):
        got = stock_targets_from_vwap(105.0, 100.0, SignalSide.LONG)
        self.assertEqual(got, (110.0, 115.0, 120.0))

    def test_short_targets_subtract_multiples_of_r(self):
        got = stock_targets_from_vwap(95.0, 100.0, SignalSide.SHORT)
        self.assertEqual(got, (90.0, 85.0, 80.0))

    def test_none_side_or_zero_r_returns_none(self):
        self.assertIsNone(stock_targets_from_vwap(100.0, 100.0, SignalSide.LONG))
        self.assertIsNone(stock_targets_from_vwap(105.0, 100.0, SignalSide.NONE))
        self.assertIsNone(stock_targets_from_vwap(105.0, 100.0, SignalSide.PENDING))


class TestPipelineContract(unittest.TestCase):
    def test_fail_compliance_emits_none(self):
        t = datetime(2026, 11, 3, 10, 15, tzinfo=NY)
        out = build_stage1_signal(
            symbol="beer",
            signal_time=t,
            activity=ActivityInput("BEER", industry="Alcohol"),
            ratios=clean_ratios(),
            bars=[],
        )
        self.assertEqual(out["symbol"], "BEER")
        self.assertEqual(out["compliance_status"], "fail")
        self.assertEqual(out["signal"], "none")
        self.assertEqual(out["strength"], "none")
        self.assertIn("compliance_reason", out)
        self.assertEqual(out["signal_id"], f"BEER:{t.isoformat()}")
        # Optional stock plan fields stay absent when VWAP never ran.
        self.assertNotIn("spot", out)
        self.assertNotIn("stock_stop", out)
        self.assertNotIn("stock_target_1r", out)

    def test_pending_disputed(self):
        t = datetime(2026, 11, 3, 10, 15, tzinfo=NY)
        out = build_stage1_signal(
            symbol="DEFN",
            signal_time=t,
            activity=ActivityInput("DEFN", activities=("weapons",)),
            ratios=clean_ratios(),
            bars=[],
        )
        self.assertEqual(out["compliance_status"], "pending")
        self.assertEqual(out["signal"], "pending")
        self.assertEqual(out["strength"], "none")

    def test_pass_runs_vwap(self):
        t0 = datetime(2026, 11, 3, 9, 30, tzinfo=NY)
        bars = []
        for i in range(20):
            px = 100 + i * 0.3
            vol = 1000 if i < 19 else 2500
            bars.append(bar(t0 + timedelta(minutes=i), px, vol, high=px + 0.2, low=px - 0.2))
        sig_t = bars[-1].ts
        out = build_stage1_signal(
            symbol="nvda",
            signal_time=sig_t,
            activity=clean_activity(),
            ratios=clean_ratios(),
            bars=bars,
            scan_run_id="test-run",
        )
        self.assertEqual(out["compliance_status"], "pass")
        self.assertIn(out["signal"], ("long", "short", "none"))
        self.assertIn("signal_time", out)
        self.assertTrue(out["signal_time"].endswith("-05:00") or out["signal_time"].endswith("-04:00"))
        if out["signal"] != "none":
            self.assertIn(out["strength"], list("ABCD"))
            self.assertIn("vwap", out)

    def test_pass_emits_optional_spot_and_stock_stop(self):
        t0 = datetime(2026, 11, 3, 9, 30, tzinfo=NY)
        bars = []
        for i in range(20):
            px = 100 + i * 0.3
            vol = 1000 if i < 19 else 2500
            bars.append(bar(t0 + timedelta(minutes=i), px, vol, high=px + 0.2, low=px - 0.2))
        sig_t = bars[-1].ts
        out = build_stage1_signal(
            symbol="nvda",
            signal_time=sig_t,
            activity=clean_activity(),
            ratios=clean_ratios(),
            bars=bars,
        )
        self.assertEqual(out["compliance_status"], "pass")
        self.assertIn("spot", out)
        self.assertIn("stock_stop", out)
        self.assertEqual(out["stock_stop"], out["vwap"])
        self.assertEqual(out["spot"], bars[-1].close)
        if out["signal"] in ("long", "short"):
            r = abs(out["spot"] - out["vwap"])
            sign = 1.0 if out["signal"] == "long" else -1.0
            self.assertAlmostEqual(out["stock_target_1r"], out["spot"] + sign * r)
            self.assertAlmostEqual(out["stock_target_2r"], out["spot"] + sign * 2 * r)
            self.assertAlmostEqual(out["stock_target_3r"], out["spot"] + sign * 3 * r)
        else:
            self.assertNotIn("stock_target_1r", out)

    def test_ratios_as_of_after_signal_time_pending(self):
        t = datetime(2026, 11, 3, 10, 0, tzinfo=NY)
        bad = FinancialRatios(
            as_of=date(2026, 12, 1),
            market_cap=100.0,
            total_debt=10.0,
            interest_bearing_securities=5.0,
            impermissible_income=1.0,
            total_revenue=80.0,
        )
        out = build_stage1_signal(
            symbol="AAPL",
            signal_time=t,
            activity=clean_activity(),
            ratios=bad,
            bars=[],
        )
        self.assertEqual(out["compliance_status"], "pending")
        self.assertIn("lookahead", out["compliance_reason"])


if __name__ == "__main__":
    unittest.main()
