"""End-to-end Stage3Recommendation build cases."""

from __future__ import annotations

import unittest

from contract.models import GateLimits, Stage1Signal, Stage2Contract, Stage2ContractResult
from contract.select import load_candidate_fixtures, load_stage1_fixtures, select_contract

from recommendation.build import (
    RecommendationError,
    build_recommendation,
    extract_stock_levels,
    run_fixtures,
)
from recommendation.plan import inspect_stock_levels
from recommendation.sharia import INACTIVE_REASON


def _signal(**overrides) -> Stage1Signal:
    base = dict(
        signal_id="NVDA:2025-11-15T10:15:00-05:00",
        symbol="NVDA",
        signal="long",
        strength="B",
        signal_time="2025-11-15T10:15:00-05:00",
        compliance_status="pass",
    )
    base.update(overrides)
    return Stage1Signal.from_dict(base)


def _signal_dict_with_levels(**overrides) -> dict:
    base = dict(
        signal_id="NVDA:2025-11-15T10:15:00-05:00",
        symbol="NVDA",
        signal="long",
        strength="B",
        signal_time="2025-11-15T10:15:00-05:00",
        compliance_status="pass",
        spot=188.5,
        stock_stop=185.0,
        vwap=187.0,
    )
    base.update(overrides)
    return base


def _passed_result(signal: Stage1Signal, **contract_overrides) -> Stage2ContractResult:
    raw = dict(
        underlying=signal.symbol,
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
    raw.update(contract_overrides)
    contract = Stage2Contract(**raw)
    return Stage2ContractResult.pass_result(signal, contract)


class TestMissingStage1Fields(unittest.TestCase):
    def test_typed_stage1_signal_missing_spot_and_stock_stop(self):
        """STOP: current Stage1Signal has no spot/stock_stop — report exactly."""
        sig = _signal(vwap=187.0)
        levels = extract_stock_levels(sig)
        gap = inspect_stock_levels(**levels)
        self.assertEqual(gap.missing, ("spot", "stock_stop"))
        self.assertEqual(gap.present, ("vwap",))

    def test_build_raises_with_exact_missing_names(self):
        sig = _signal(vwap=187.0)
        res = _passed_result(sig)
        with self.assertRaises(RecommendationError) as ctx:
            build_recommendation(sig, res)
        msg = str(ctx.exception)
        self.assertIn("spot", msg)
        self.assertIn("stock_stop", msg)
        self.assertIn("missing:", msg)

    def test_fixture_stage1_signals_lack_stock_levels(self):
        for sig in load_stage1_fixtures():
            gap = inspect_stock_levels(spot=None, stock_stop=None, vwap=sig.vwap)
            self.assertTrue(
                gap.missing,
                msg=f"{sig.signal_id} unexpectedly complete",
            )


class TestBuildRecommendation(unittest.TestCase):
    def test_happy_path_numbers_inactive_and_variable_rr(self):
        raw = _signal_dict_with_levels(strength="B")
        sig = Stage1Signal.from_dict(raw)
        res = _passed_result(sig)
        rec = build_recommendation(raw, res)

        self.assertEqual(rec.signal_id, sig.signal_id)
        self.assertEqual(rec.entry, 2.20)
        self.assertLess(rec.stop_loss, rec.entry)
        self.assertEqual(len(rec.targets), 3)
        self.assertGreater(rec.targets[0], rec.entry)
        # Not the old fixed 1.0-for-all plan: RR depends on stock geometry
        self.assertGreater(rec.reward_risk, 0)
        self.assertEqual(rec.signal_strength, "B")
        self.assertIn(rec.contract_quality, ("A", "B", "C"))
        self.assertNotEqual(rec.contract_quality, "D")
        self.assertFalse(rec.trading_active)
        self.assertEqual(rec.inactive_reason, INACTIVE_REASON)

    def test_rr_differs_across_opportunities(self):
        base = _signal_dict_with_levels()
        sig = Stage1Signal.from_dict(base)
        res = _passed_result(sig)
        a = build_recommendation(
            {**base, "spot": 100.0, "stock_stop": 98.0, "vwap": 99.5}, res
        )
        b = build_recommendation(
            {**base, "spot": 100.0, "stock_stop": 98.0, "vwap": 94.0}, res
        )
        self.assertNotEqual(a.reward_risk, b.reward_risk)

    def test_final_grade_capped_by_weaker_signal(self):
        raw = _signal_dict_with_levels(strength="D")
        sig = Stage1Signal.from_dict(raw)
        res = _passed_result(
            sig,
            bid=2.17,
            ask=2.20,
            spread=0.03,
            premium=2.185,
            open_interest=8000,
        )
        rec = build_recommendation(raw, res)
        self.assertEqual(rec.contract_quality, "A")
        self.assertEqual(rec.final_grade, "D")

    def test_final_grade_capped_by_weaker_contract_still_not_d_quality(self):
        raw = _signal_dict_with_levels(strength="A")
        sig = Stage1Signal.from_dict(raw)
        res = _passed_result(
            sig,
            bid=2.00,
            ask=2.20,
            spread=0.20,
            premium=2.10,
            open_interest=9000,
        )
        rec = build_recommendation(raw, res, gate_limits=GateLimits())
        self.assertEqual(rec.contract_quality, "C")
        self.assertEqual(rec.final_grade, "C")

    def test_rejects_failed_stage2(self):
        raw = _signal_dict_with_levels()
        sig = Stage1Signal.from_dict(raw)
        res = Stage2ContractResult.fail_result(sig, "spread_too_wide")
        with self.assertRaises(RecommendationError):
            build_recommendation(raw, res)

    def test_rejects_signal_id_mismatch(self):
        raw = _signal_dict_with_levels()
        other = _signal(signal_id="AAPL:2025-11-15T10:15:00-05:00", symbol="AAPL")
        res = _passed_result(other)
        with self.assertRaises(RecommendationError):
            build_recommendation(raw, res)

    def test_rejects_none_strength(self):
        raw = _signal_dict_with_levels(strength="none", signal="long")
        sig = Stage1Signal.from_dict(raw)
        res = _passed_result(sig)
        with self.assertRaises(RecommendationError):
            build_recommendation(raw, res)

    def test_to_dict_roundtrip(self):
        raw = _signal_dict_with_levels()
        sig = Stage1Signal.from_dict(raw)
        rec = build_recommendation(raw, _passed_result(sig))
        again = rec.from_dict(rec.to_dict())
        self.assertEqual(again.to_dict(), rec.to_dict())

    def test_run_fixtures_skips_until_stage1_has_levels(self):
        # Current fixtures have no spot/stock_stop → empty list (not fake RR)
        self.assertEqual(run_fixtures(), [])

    def test_fixture_alignment_counts_stage2_passes(self):
        signals = load_stage1_fixtures()
        candidates = load_candidate_fixtures()
        n_pass = sum(1 for s in signals if select_contract(s, candidates).passed)
        self.assertGreaterEqual(n_pass, 1)


if __name__ == "__main__":
    unittest.main()
