"""Tests for weaker_grade / contract_quality / final_grade (no compensation)."""

from __future__ import annotations

import unittest

from contract.models import Stage2Contract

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
        # spread 0.10/2.20 ≈ 4.5% → B; OI 5400 → A; prem 2.15 → A → weaker B
        # Tighten spread for A across the board.
        c = _contract(bid=2.17, ask=2.20, spread=0.03, premium=2.185, open_interest=6000)
        self.assertEqual(contract_quality_grade(c), "A")

    def test_wide_spread_caps_at_d(self):
        # ~9% spread → D regardless of strong liquidity/premium
        c = _contract(bid=2.00, ask=2.20, spread=0.20, premium=2.10, open_interest=9000)
        self.assertEqual(contract_quality_grade(c), "D")

    def test_low_liquidity_caps_grade(self):
        c = _contract(
            bid=2.17,
            ask=2.20,
            spread=0.03,
            premium=2.185,
            open_interest=600,
            volume=0,
        )
        self.assertEqual(contract_quality_grade(c), "D")

    def test_premium_far_from_mid_caps_grade(self):
        # prem near band edge (~1.05) → D premium subgrade
        c = _contract(
            bid=1.00,
            ask=1.10,
            spread=0.10,
            premium=1.05,
            open_interest=9000,
        )
        self.assertEqual(contract_quality_grade(c), "D")

    def test_no_compensatory_blend_of_subgrades(self):
        # Two A factors + one D → D (not averaged to B/C)
        c = _contract(
            bid=2.17,
            ask=2.20,
            spread=0.03,
            premium=2.185,
            open_interest=600,
            volume=0,
        )
        self.assertEqual(contract_quality_grade(c), "D")


class TestFinalGrade(unittest.TestCase):
    def test_weaker_of_signal_and_contract(self):
        self.assertEqual(final_grade("A", "B"), "B")
        self.assertEqual(final_grade("C", "A"), "C")
        self.assertEqual(final_grade("B", "B"), "B")
        self.assertEqual(final_grade("A", "D"), "D")
        self.assertEqual(final_grade("D", "A"), "D")

    def test_no_compensation_strong_signal_weak_contract(self):
        self.assertEqual(final_grade("A", "D"), "D")

    def test_no_compensation_weak_signal_strong_contract(self):
        self.assertEqual(final_grade("D", "A"), "D")

    def test_rejects_none_strength(self):
        with self.assertRaises(ValueError):
            final_grade("none", "A")


if __name__ == "__main__":
    unittest.main()
