"""AAOIFI compliance: activity → dated ratios → pass/fail/pending."""

from __future__ import annotations

import sys
import unittest
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SIGNAL_DIR = Path(__file__).resolve().parents[1] / "signal"
sys.path.insert(0, str(SIGNAL_DIR))

from aaoifi import (  # noqa: E402
    ActivityInput,
    ComplianceStatus,
    FinancialRatios,
    screen_activity,
    screen_compliance,
    screen_ratios,
)

NY = ZoneInfo("America/New_York")


def ratios_ok(as_of=date(2026, 6, 30), **overrides):
    base = dict(
        as_of=as_of,
        market_cap=100.0,
        total_debt=20.0,
        interest_bearing_securities=10.0,
        impermissible_income=1.0,
        total_revenue=50.0,
    )
    base.update(overrides)
    return FinancialRatios(**base)


class TestActivity(unittest.TestCase):
    def test_fail_alcohol(self):
        st, reason = screen_activity(
            ActivityInput("BEER", industry="Beverages - Alcohol")
        )
        self.assertEqual(st, ComplianceStatus.FAIL)
        self.assertIn("alcohol", reason)

    def test_disputed_weapons_pending(self):
        st, reason = screen_activity(
            ActivityInput("XYZ", activities=("weapons",))
        )
        self.assertEqual(st, ComplianceStatus.PENDING)
        self.assertIn("disputed", reason)

    def test_clean_tech_pass(self):
        st, reason = screen_activity(
            ActivityInput("AAPL", sector="Technology", industry="Consumer Electronics")
        )
        self.assertEqual(st, ComplianceStatus.PASS)


class TestRatios(unittest.TestCase):
    def test_pass_within_thresholds(self):
        st, reason, metrics = screen_ratios(
            ratios_ok(), evaluation_time=date(2026, 11, 3)
        )
        self.assertEqual(st, ComplianceStatus.PASS)
        self.assertLessEqual(metrics["debt_to_market_cap"], 0.30)

    def test_fail_high_debt(self):
        st, reason, _ = screen_ratios(
            ratios_ok(total_debt=50.0), evaluation_time=date(2026, 11, 3)
        )
        self.assertEqual(st, ComplianceStatus.FAIL)
        self.assertIn("debt_to_market_cap", reason)

    def test_aaoifi_30pct_not_33pct(self):
        """SS 21 §3/4/2 is 30%; 31% must fail (would wrongly pass under 33%)."""
        st, reason, _ = screen_ratios(
            ratios_ok(total_debt=31.0), evaluation_time=date(2026, 11, 3)
        )
        self.assertEqual(st, ComplianceStatus.FAIL)
        self.assertIn("debt_to_market_cap", reason)

    def test_lookahead_rejected(self):
        st, reason, _ = screen_ratios(
            ratios_ok(as_of=date(2026, 12, 1)),
            evaluation_time=date(2026, 11, 3),
        )
        self.assertEqual(st, ComplianceStatus.PENDING)
        self.assertIn("lookahead", reason)

    def test_incomplete_pending(self):
        st, reason, _ = screen_ratios(
            FinancialRatios(as_of=date(2026, 6, 30), market_cap=100.0),
            evaluation_time=date(2026, 11, 3),
        )
        self.assertEqual(st, ComplianceStatus.PENDING)
        self.assertIn("incomplete", reason)


class TestOrderedScreen(unittest.TestCase):
    def test_activity_fail_skips_ratios(self):
        res = screen_compliance(
            ActivityInput("BANK", industry="Banks - Diversified"),
            ratios_ok(),
            evaluation_time=datetime(2026, 11, 3, 10, 0, tzinfo=NY),
        )
        self.assertEqual(res.status, ComplianceStatus.FAIL)
        self.assertIsNone(res.ratios_status)

    def test_disputed_pending_before_ratios(self):
        res = screen_compliance(
            ActivityInput("DEF", activities=("defense",)),
            ratios_ok(),
            evaluation_time=datetime(2026, 11, 3, 10, 0, tzinfo=NY),
        )
        self.assertEqual(res.status, ComplianceStatus.PENDING)
        self.assertIn("disputed", res.reason)

    def test_full_pass(self):
        res = screen_compliance(
            ActivityInput("AAPL", sector="Technology", industry="Consumer Electronics"),
            ratios_ok(),
            evaluation_time=datetime(2026, 11, 3, 10, 0, tzinfo=NY),
        )
        self.assertEqual(res.status, ComplianceStatus.PASS)
        fields = res.as_contract_fields()
        self.assertEqual(fields["compliance_status"], "pass")
        self.assertNotIn("compliance_reason", fields)


if __name__ == "__main__":
    unittest.main()
