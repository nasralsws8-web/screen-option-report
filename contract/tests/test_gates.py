"""Unit tests for Stage 2 hard gates (no compensatory scoring)."""

from __future__ import annotations

import os
import sys
import unittest
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from contract.gates import (  # noqa: E402
    FAIL_EXPIRY_TOO_FAR,
    FAIL_LIQUIDITY_TOO_LOW,
    FAIL_PREMIUM_PRICE_RATIO,
    FAIL_PREMIUM_TOO_HIGH,
    FAIL_PREMIUM_TOO_LOW,
    FAIL_SPREAD_TOO_WIDE,
    FAIL_ZERO_DTE,
    check_expiry,
    check_liquidity,
    check_premium_price,
    check_spread,
    days_to_expiry,
    evaluate_candidate,
    spread_pct,
)
from contract.models import GateLimits, OptionCandidate  # noqa: E402


def _cand(**overrides):
    base = dict(
        underlying="NVDA",
        option_symbol="NVDA251121C00190000",
        right="call",
        strike=190,
        expiry="2025-11-21",
        bid=2.10,
        ask=2.20,
        volume=1200,
        open_interest=5400,
        underlying_price=188.5,
    )
    base.update(overrides)
    return OptionCandidate(**base)


ASOF = date(2025, 11, 15)
LIMITS = GateLimits()


class TestSpreadGate(unittest.TestCase):
    def test_spread_pct(self):
        self.assertAlmostEqual(spread_pct(2.10, 2.20), 0.10 / 2.20, places=6)

    def test_pass_tight_spread(self):
        self.assertIsNone(check_spread(_cand(), LIMITS))

    def test_fail_wide_spread(self):
        # (2.60-2.00)/2.60 ≈ 23% > 10%
        reason = check_spread(_cand(bid=2.00, ask=2.60), LIMITS)
        self.assertEqual(reason, FAIL_SPREAD_TOO_WIDE)


class TestLiquidityGate(unittest.TestCase):
    def test_pass_high_oi(self):
        self.assertIsNone(check_liquidity(_cand(), LIMITS))

    def test_fail_low_oi(self):
        reason = check_liquidity(_cand(open_interest=100, volume=50), LIMITS)
        self.assertEqual(reason, FAIL_LIQUIDITY_TOO_LOW)

    def test_volume_fallback_when_oi_zero(self):
        self.assertIsNone(
            check_liquidity(_cand(open_interest=0, volume=600), LIMITS)
        )


class TestPremiumPriceGate(unittest.TestCase):
    def test_pass_in_band(self):
        self.assertIsNone(check_premium_price(_cand(), LIMITS))

    def test_fail_too_low(self):
        reason = check_premium_price(_cand(bid=0.40, ask=0.50), LIMITS)
        self.assertEqual(reason, FAIL_PREMIUM_TOO_LOW)

    def test_fail_too_high(self):
        reason = check_premium_price(_cand(bid=4.00, ask=4.20), LIMITS)
        self.assertEqual(reason, FAIL_PREMIUM_TOO_HIGH)

    def test_fail_premium_to_price_ratio(self):
        # mid 2.15 / 20 = 10.75% > 5%
        reason = check_premium_price(
            _cand(underlying_price=20.0, bid=2.10, ask=2.20), LIMITS
        )
        self.assertEqual(reason, FAIL_PREMIUM_PRICE_RATIO)


class TestExpiryGate(unittest.TestCase):
    def test_dte(self):
        self.assertEqual(days_to_expiry("2025-11-21", ASOF), 6)

    def test_pass_within_window(self):
        self.assertIsNone(check_expiry(_cand(), LIMITS, ASOF))

    def test_fail_zero_dte(self):
        reason = check_expiry(_cand(expiry="2025-11-15"), LIMITS, ASOF)
        self.assertEqual(reason, FAIL_ZERO_DTE)

    def test_fail_too_far(self):
        reason = check_expiry(_cand(expiry="2025-12-15"), LIMITS, ASOF)
        self.assertEqual(reason, FAIL_EXPIRY_TOO_FAR)


class TestEvaluateOrder(unittest.TestCase):
    def test_first_fail_is_spread_not_liquidity(self):
        # Wide spread AND low OI — spread is checked first.
        ok, reason = evaluate_candidate(
            _cand(bid=1.00, ask=2.00, open_interest=10, volume=0),
            LIMITS,
            ASOF,
        )
        self.assertFalse(ok)
        self.assertEqual(reason, FAIL_SPREAD_TOO_WIDE)

    def test_all_gates_pass(self):
        ok, reason = evaluate_candidate(_cand(), LIMITS, ASOF)
        self.assertTrue(ok)
        self.assertIsNone(reason)


if __name__ == "__main__":
    unittest.main()
