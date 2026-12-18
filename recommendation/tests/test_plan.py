"""Tests for stock-level plan (no premium conversion / no delta)."""

from __future__ import annotations

import unittest

from recommendation.plan import (
    REQUIRED_STOCK_LEVEL_FIELDS,
    PlanLimits,
    PlanRejected,
    build_stock_plan,
    inspect_stock_levels,
    stock_reward_risk,
)


class TestStockRewardRisk(unittest.TestCase):
    def test_long_one_to_one(self):
        self.assertEqual(
            stock_reward_risk(spot=100.0, target=102.0, stop=98.0, side="long"),
            1.0,
        )

    def test_long_two_to_one(self):
        self.assertEqual(
            stock_reward_risk(spot=100.0, target=104.0, stop=98.0, side="long"),
            2.0,
        )

    def test_short_one_to_one(self):
        self.assertEqual(
            stock_reward_risk(spot=100.0, target=98.0, stop=102.0, side="short"),
            1.0,
        )

    def test_zero_when_invalid(self):
        self.assertEqual(
            stock_reward_risk(spot=100.0, target=99.0, stop=98.0, side="long"),
            0.0,
        )

    def test_caps_at_ten(self):
        self.assertEqual(
            stock_reward_risk(spot=100.0, target=200.0, stop=99.0, side="long"),
            10.0,
        )


class TestInspectStockLevels(unittest.TestCase):
    def test_required_includes_spot_and_vwap(self):
        self.assertEqual(REQUIRED_STOCK_LEVEL_FIELDS, ("spot", "vwap"))

    def test_spot_missing_message(self):
        gap = inspect_stock_levels(vwap=100.0)
        self.assertIn("spot", gap.missing)
        self.assertIn("missing spot", gap.message())

    def test_stock_stop_optional_when_vwap_present(self):
        gap = inspect_stock_levels(spot=100.0, vwap=98.0)
        self.assertEqual(gap.missing, ())
        self.assertIn("spot", gap.present)
        self.assertIn("vwap", gap.present)

    def test_complete_with_explicit_stop(self):
        gap = inspect_stock_levels(spot=100.0, stock_stop=98.0, vwap=98.0)
        self.assertEqual(gap.missing, ())
        self.assertIn("stock_stop", gap.present)


class TestBuildStockPlan(unittest.TestCase):
    def test_entry_is_ask_stop_and_targets_are_stock(self):
        plan = build_stock_plan(
            ask=2.20,
            spot=188.5,
            vwap=185.0,
            stock_stop=185.0,
            side="long",
        )
        self.assertEqual(plan.entry, 2.20)  # option ask
        self.assertEqual(plan.stop_loss, 185.0)  # stock
        # targets = spot + |spot−vwap| × {1,2,3}
        self.assertEqual(plan.targets, (192.0, 195.5, 199.0))
        self.assertEqual(plan.reward_risk, (1.0, 2.0, 3.0))
        self.assertAlmostEqual(plan.stop_distance_pct, 3.5 / 188.5, places=6)
        self.assertEqual(plan.risk, 3.5)
        # Must not look like old premium conversion (stop was 1.10 etc.)
        self.assertGreater(plan.stop_loss, plan.entry)

    def test_stop_distance_pct_formula(self):
        plan = build_stock_plan(
            ask=1.5,
            spot=100.0,
            vwap=98.0,
            side="long",
        )
        self.assertAlmostEqual(plan.stop_distance_pct, 0.02, places=6)

    def test_no_premium_risk_conversion(self):
        plan = build_stock_plan(
            ask=2.0,
            spot=100.0,
            vwap=98.0,
            side="long",
        )
        # Old bug: stop = entry * (1 - stock_risk_frac) = 1.96
        self.assertNotAlmostEqual(plan.stop_loss, 1.96, places=2)
        self.assertEqual(plan.stop_loss, 98.0)

    def test_short_targets_below_spot(self):
        plan = build_stock_plan(
            ask=1.95,
            spot=225.0,
            vwap=230.0,
            stock_stop=230.0,
            side="short",
        )
        self.assertEqual(plan.entry, 1.95)
        self.assertEqual(plan.stop_loss, 230.0)
        self.assertEqual(plan.targets, (220.0, 215.0, 210.0))
        self.assertEqual(plan.reward_risk, (1.0, 2.0, 3.0))

    def test_rr_varies_with_asymmetric_stop(self):
        # stock_stop farther than |spot−vwap| → TP1 RR < 1
        plan = build_stock_plan(
            ask=2.0,
            spot=100.0,
            vwap=99.0,  # unit=1
            stock_stop=97.0,  # risk=3
            side="long",
        )
        self.assertAlmostEqual(plan.targets[0], 101.0, places=4)
        self.assertAlmostEqual(plan.primary_reward_risk, 1.0 / 3.0, places=4)

    def test_rejects_tiny_spot_vwap_distance(self):
        with self.assertRaises(PlanRejected) as ctx:
            build_stock_plan(
                ask=2.0,
                spot=100.0,
                vwap=99.9,  # 0.1% < 0.25% default
                side="long",
            )
        self.assertIn("spot_vwap_distance_too_small", str(ctx.exception))

    def test_min_distance_override_allows_small_extension(self):
        plan = build_stock_plan(
            ask=2.0,
            spot=100.0,
            vwap=99.9,
            side="long",
            limits=PlanLimits(min_spot_vwap_frac=0.0005),
        )
        self.assertEqual(plan.entry, 2.0)
        self.assertGreater(plan.primary_reward_risk, 0)

    def test_rejects_bad_side_geometry(self):
        with self.assertRaises(ValueError):
            build_stock_plan(
                ask=2.0, spot=100.0, vwap=101.0, stock_stop=101.0, side="long"
            )
        with self.assertRaises(ValueError):
            build_stock_plan(
                ask=2.0, spot=100.0, vwap=99.0, stock_stop=99.0, side="short"
            )


if __name__ == "__main__":
    unittest.main()
