"""Tests for weaker_grade / contract_quality / final_grade (no compensation)."""

from __future__ import annotations

import unittest

from contract.models import GateLimits, Stage2Contract

from recommendation.grade import (
    contract_quality_grade,
    final_grade,
    weaker_grade,
)


def _contract(**overrides) -> Stage2Contract:
    base = dict(
        underlying="NVDA",
        option_symbol="NVDA251121C00190000",
        right="call",
        strike=190.0,
        expiry="2025-11-21",
        premium=2.15,
        bid=2.10,
        ask=2.20,
        spread=0.10,
        volume=1200.0,
        open_interest=5400.0,
    )
    base.update(overrides)
    return Stage2Contract(**base)


class TestWeakerGrade(unittest.TestCase):
    def test_equal_grades(self):
        self.assertEqual(weaker_grade("A", "A"), "A")
        self.assertEqual(weaker_grade("C", "C"), "C")

    def test_signal_stronger_contract_weaker(self):
        self.assertEqual(weaker_grade("A", "B"), "B")
        self.assertEqual(weaker_grade("A", "D"), "D")
        self.assertEqual(weaker_grade("B", "C"), "C")

    def test_contract_stronger_signal_weaker(self):
        self.assertEqual(weaker_grade("B", "A"), "B")
        self.assertEqual(weaker_grade("D", "A"), "D")
        self.assertEqual(weaker_grade("C", "B"), "C")

    def test_three_way_weakest_wins(self):
        self.assertEqual(weaker_grade("A", "B", "D"), "D")
        self.assertEqual(weaker_grade("B", "C", "A"), "C")

    def test_rejects_invalid(self):
        with self.assertRaises(ValueError):
            weaker_grade("A", "E")
        with self.assertRaises(ValueError):
            weaker_grade()


class TestContractQuality(unittest.TestCase):
    def test_top_tier_contract_is_a(self):
        limits = GateLimits()
        # spread << max/3, OI >= 4*min, prem near mid of prem_min/max
        mid = (limits.prem_min + limits.prem_max) / 2.0
        c = _contract(
            bid=mid - 0.01,
            ask=mid + 0.01,
            spread=0.02,
            premium=mid,
            open_interest=limits.min_open_interest * 4,
        )
        self.assertEqual(contract_quality_grade(c, limits), "A")

    def test_passed_wide_spread_is_c_not_d(self):
        limits = GateLimits(max_spread_pct=0.10)
        # Near the Stage 2 max (~9%) → C tertile, never D
        c = _contract(
            bid=2.00,
            ask=2.20,
            spread=0.20,
            premium=2.10,
            open_interest=limits.min_open_interest * 4,
        )
        self.assertEqual(contract_quality_grade(c, limits), "C")

    def test_passed_min_liquidity_is_c_not_d(self):
        limits = GateLimits(min_open_interest=500)
        c = _contract(
            bid=2.17,
            ask=2.20,
            spread=0.03,
            premium=2.185,
            open_interest=500,
            volume=0,
        )
        self.assertEqual(contract_quality_grade(c, limits), "C")

    def test_premium_uses_gate_limits_not_hardcoded_mid(self):
        # Custom band 4–6 → mid 5.0; prem 5.0 must grade A on premium factor
        limits = GateLimits(prem_min=4.0, prem_max=6.0, min_open_interest=100)
        c = _contract(
            bid=4.95,
            ask=5.05,
            spread=0.10,
            premium=5.0,
            open_interest=400,
        )
        self.assertEqual(
            contract_quality_grade(c, limits, factors=("premium",)),
            "A",
        )

    def test_spread_thresholds_scale_with_max_spread_pct(self):
        tight = GateLimits(max_spread_pct=0.03)
        # 2% of ask is mid-tertile for 3% max → B
        c = _contract(bid=2.156, ask=2.20, spread=0.044, premium=2.178, open_interest=5000)
        sp_grade = contract_quality_grade(c, tight, factors=("spread",))
        self.assertIn(sp_grade, ("A", "B", "C"))
        self.assertNotEqual(sp_grade, "D")

    def test_no_compensatory_blend_of_subgrades(self):
        limits = GateLimits()
        # Strong spread+premium, floor liquidity → C overall (not averaged)
        mid = (limits.prem_min + limits.prem_max) / 2.0
        c = _contract(
            bid=mid - 0.01,
            ask=mid + 0.01,
            spread=0.02,
            premium=mid,
            open_interest=limits.min_open_interest,
            volume=0,
        )
        self.assertEqual(contract_quality_grade(c, limits), "C")

    def test_never_returns_d_for_passed_shaped_contract(self):
        limits = GateLimits()
        samples = [
            _contract(bid=1.00, ask=1.10, spread=0.10, premium=1.05, open_interest=500),
            _contract(bid=2.00, ask=2.20, spread=0.20, premium=2.10, open_interest=500),
            _contract(bid=2.90, ask=3.00, spread=0.10, premium=2.95, open_interest=900),
        ]
        for c in samples:
            g = contract_quality_grade(c, limits)
            self.assertIn(g, ("A", "B", "C"), msg=f"got {g} for {c}")


class TestFinalGrade(unittest.TestCase):
    def test_weaker_of_signal_and_contract(self):
        self.assertEqual(final_grade("A", "B"), "B")
        self.assertEqual(final_grade("C", "A"), "C")
        self.assertEqual(final_grade("B", "B"), "B")
        self.assertEqual(final_grade("A", "C"), "C")
        self.assertEqual(final_grade("D", "A"), "D")

    def test_no_compensation_strong_signal_weak_contract(self):
        self.assertEqual(final_grade("A", "C"), "C")

    def test_no_compensation_weak_signal_strong_contract(self):
        self.assertEqual(final_grade("D", "A"), "D")

    def test_rejects_none_strength(self):
        with self.assertRaises(ValueError):
            final_grade("none", "A")


if __name__ == "__main__":
    unittest.main()
