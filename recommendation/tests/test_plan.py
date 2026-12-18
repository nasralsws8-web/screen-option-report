"""Tests for premium entry / stop / targets / reward:risk."""

from __future__ import annotations

import unittest

from recommendation.plan import (
    PlanLimits,
    build_premium_plan,
    reward_risk_ratio,
)


class TestRewardRiskRatio(unittest.TestCase):
    def test_one_to_one(self):
        self.assertEqual(reward_risk_ratio(2.0, 3.0, 1.0), 1.0)

    def test_two_to_one(self):
        self.assertEqual(reward_risk_ratio(2.0, 4.0, 1.0), 2.0)

    def test_zero_when_invalid(self):
        self.assertEqual(reward_risk_ratio(2.0, 1.5, 1.0), 0.0)  # target below entry
        self.assertEqual(reward_risk_ratio(2.0, 3.0, 2.5), 0.0)  # stop above entry
        self.assertEqual(reward_risk_ratio(0.0, 3.0, 1.0), 0.0)

    def test_caps_at_ten(self):
        self.assertEqual(reward_risk_ratio(1.0, 100.0, 0.9), 10.0)


class TestBuildPremiumPlan(unittest.TestCase):
    def test_default_plan_from_ask(self):
        plan = build_premium_plan(2.20)
        self.assertEqual(plan.entry, 2.20)
        self.assertEqual(plan.stop_loss, 1.10)  # 50% risk
        self.assertEqual(plan.risk, 1.10)
        self.assertEqual(plan.targets, (3.3, 4.4, 5.5))
        self.assertEqual(plan.reward_risk, (1.0, 2.0, 3.0))
        self.assertEqual(plan.primary_reward_risk, 1.0)

    def test_rr_matches_formula_for_each_target(self):
        plan = build_premium_plan(2.0)
        for target, expected_rr in zip(plan.targets, plan.reward_risk):
            self.assertEqual(
                reward_risk_ratio(plan.entry, target, plan.stop_loss),
                expected_rr,
            )

    def test_custom_stop_and_multiples(self):
        limits = PlanLimits(stop_fraction=0.25, target_reward_multiples=(1.5, 3.0))
        plan = build_premium_plan(4.0, limits=limits)
        self.assertEqual(plan.entry, 4.0)
        self.assertEqual(plan.risk, 1.0)
        self.assertEqual(plan.stop_loss, 3.0)
        self.assertEqual(plan.targets, (5.5, 7.0))
        self.assertEqual(plan.reward_risk, (1.5, 3.0))
        self.assertEqual(plan.primary_reward_risk, 1.5)

    def test_rejects_non_positive_ask(self):
        with self.assertRaises(ValueError):
            build_premium_plan(0)
        with self.assertRaises(ValueError):
            build_premium_plan(-1)

    def test_rejects_bad_stop_fraction(self):
        with self.assertRaises(ValueError):
            build_premium_plan(2.0, limits=PlanLimits(stop_fraction=0))
        with self.assertRaises(ValueError):
            build_premium_plan(2.0, limits=PlanLimits(stop_fraction=1.0))

    def test_rejects_empty_or_non_positive_multiples(self):
        with self.assertRaises(ValueError):
            build_premium_plan(2.0, limits=PlanLimits(target_reward_multiples=()))
        with self.assertRaises(ValueError):
            build_premium_plan(2.0, limits=PlanLimits(target_reward_multiples=(0.0,)))


if __name__ == "__main__":
    unittest.main()
