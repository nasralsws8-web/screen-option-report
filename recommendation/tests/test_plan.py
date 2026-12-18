"""Tests for stock→premium plan and missing Stage1 field detection."""

from __future__ import annotations

import unittest

from recommendation.plan import (
    REQUIRED_STOCK_LEVEL_FIELDS,
    PlanLimits,
    build_stock_linked_plan,
    inspect_stock_levels,
    reward_risk_ratio,
)


class TestRewardRiskRatio(unittest.TestCase):
    def test_one_to_one(self):
        self.assertEqual(reward_risk_ratio(2.0, 3.0, 1.0), 1.0)

    def test_two_to_one(self):
        self.assertEqual(reward_risk_ratio(2.0, 4.0, 1.0), 2.0)

    def test_zero_when_invalid(self):
        self.assertEqual(reward_risk_ratio(2.0, 1.5, 1.0), 0.0)
        self.assertEqual(reward_risk_ratio(2.0, 3.0, 2.5), 0.0)
        self.assertEqual(reward_risk_ratio(0.0, 3.0, 1.0), 0.0)

    def test_caps_at_ten(self):
        self.assertEqual(reward_risk_ratio(1.0, 100.0, 0.9), 10.0)


class TestInspectStockLevels(unittest.TestCase):
    def test_required_field_names(self):
        self.assertEqual(
            REQUIRED_STOCK_LEVEL_FIELDS,
            ("spot", "stock_stop", "vwap"),
        )

    def test_all_missing_on_empty(self):
        gap = inspect_stock_levels()
        self.assertEqual(gap.missing, ("spot", "stock_stop", "vwap"))
        self.assertIn("spot", gap.message())
        self.assertIn("stock_stop", gap.message())

    def test_vwap_alone_still_missing_spot_and_stop(self):
        gap = inspect_stock_levels(vwap=100.0)
        self.assertEqual(gap.missing, ("spot", "stock_stop"))
        self.assertEqual(gap.present, ("vwap",))

    def test_complete_levels(self):
        gap = inspect_stock_levels(spot=100.0, stock_stop=98.0, vwap=99.0)
        self.assertEqual(gap.missing, ())
        self.assertEqual(set(gap.present), {"spot", "stock_stop", "vwap"})


class TestBuildStockLinkedPlan(unittest.TestCase):
    def test_long_rr_varies_with_vwap_extension(self):
        tight = build_stock_linked_plan(
            ask=2.0,
            spot=100.0,
            stock_stop=98.0,  # 2% risk
            vwap=99.5,  # small extension
            side="long",
        )
        wide = build_stock_linked_plan(
            ask=2.0,
            spot=100.0,
            stock_stop=98.0,
            vwap=96.0,  # larger |spot−vwap|
            side="long",
        )
        self.assertEqual(tight.entry, 2.0)
        self.assertAlmostEqual(tight.stop_loss, 2.0 * (1 - 0.02), places=4)
        self.assertGreater(wide.primary_reward_risk, tight.primary_reward_risk)
        self.assertNotEqual(tight.primary_reward_risk, wide.primary_reward_risk)

    def test_short_stop_above_spot(self):
        plan = build_stock_linked_plan(
            ask=1.95,
            spot=225.0,
            stock_stop=230.0,
            vwap=228.0,
            side="short",
        )
        self.assertLess(plan.stop_loss, plan.entry)
        self.assertGreater(plan.targets[0], plan.entry)
        self.assertGreater(plan.primary_reward_risk, 0)

    def test_rr_matches_formula_for_each_target(self):
        plan = build_stock_linked_plan(
            ask=2.2,
            spot=188.5,
            stock_stop=185.0,
            vwap=187.0,
            side="long",
        )
        for target, expected_rr in zip(plan.targets, plan.reward_risk):
            self.assertEqual(
                reward_risk_ratio(plan.entry, target, plan.stop_loss),
                expected_rr,
            )

    def test_custom_multiples(self):
        limits = PlanLimits(target_reward_multiples=(1.5, 3.0))
        plan = build_stock_linked_plan(
            ask=4.0,
            spot=100.0,
            stock_stop=96.0,
            vwap=100.0,  # no extension → multiples stay 1.5 / 3.0
            side="long",
            limits=limits,
        )
        self.assertEqual(len(plan.targets), 2)
        self.assertAlmostEqual(plan.reward_risk[0], 1.5, places=4)
        self.assertAlmostEqual(plan.reward_risk[1], 3.0, places=4)

    def test_rejects_bad_side_geometry(self):
        with self.assertRaises(ValueError):
            build_stock_linked_plan(
                ask=2.0, spot=100.0, stock_stop=101.0, vwap=99.0, side="long"
            )
        with self.assertRaises(ValueError):
            build_stock_linked_plan(
                ask=2.0, spot=100.0, stock_stop=99.0, vwap=101.0, side="short"
            )

    def test_rejects_non_positive_ask(self):
        with self.assertRaises(ValueError):
            build_stock_linked_plan(
                ask=0, spot=100.0, stock_stop=98.0, vwap=99.0, side="long"
            )


if __name__ == "__main__":
    unittest.main()
