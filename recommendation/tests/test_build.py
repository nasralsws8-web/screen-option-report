"""End-to-end Stage3Recommendation build cases."""

from __future__ import annotations

import unittest

from contract.models import GateLimits, Stage1Signal, Stage2Contract, Stage2ContractResult
from contract.select import select_contract, load_candidate_fixtures

from recommendation.build import (
    RecommendationError,
    build_recommendation,
    extract_stock_levels,
    load_stage1_level_fixtures,
    run_fixtures,
)
from recommendation.plan import inspect_stock_levels
from recommendation.sharia import INACTIVE_REASON


def _passed_result(signal: Stage1Signal, **contract_overrides) -> Stage2ContractResult:
    raw = dict(
        underlying=signal.symbol,
        option_symbol=f"{signal.symbol}251121C00190000",
        right="call" if signal.signal == "long" else "put",
        strike=190.0 if signal.signal == "long" else 220.0,
        expiry="2025-11-21",
        premium=2.15,
        bid=2.10,
        ask=2.20,
        spread=0.10,
        volume=1200.0,
        open_interest=5400.0,
    )
    raw.update(contract_overrides)
    return Stage2ContractResult.pass_result(signal, Stage2Contract(**raw))


def _levels(**overrides) -> dict:
    base = dict(
        signal_id="NVDA:2025-11-15T10:15:00-05:00",
        symbol="NVDA",
        signal="long",
        strength="B",
        signal_time="2025-11-15T10:15:00-05:00",
        compliance_status="pass",
        spot=188.5,
        vwap=185.0,
        stock_stop=185.0,
    )
    base.update(overrides)
    return base


class TestMissingSpot(unittest.TestCase):
    def test_legacy_without_spot_rejected(self):
        sig = Stage1Signal.from_dict(
            {
                "signal_id": "NVDA:2025-11-15T10:15:00-05:00",
                "symbol": "NVDA",
                "signal": "long",
                "strength": "B",
                "signal_time": "2025-11-15T10:15:00-05:00",
                "compliance_status": "pass",
                "vwap": 185.0,
            }
        )
        with self.assertRaises(RecommendationError) as ctx:
            build_recommendation(sig, _passed_result(sig))
        self.assertIn("missing spot", str(ctx.exception))

    def test_typed_extract_has_no_spot_today(self):
        sig = Stage1Signal.from_dict(
            {
                "signal_id": "NVDA:2025-11-15T10:15:00-05:00",
                "symbol": "NVDA",
                "signal": "long",
                "strength": "B",
                "signal_time": "2025-11-15T10:15:00-05:00",
                "compliance_status": "pass",
                "vwap": 185.0,
            }
        )
        levels = extract_stock_levels(sig)
        self.assertIsNone(levels["spot"])
        gap = inspect_stock_levels(**levels)
        self.assertIn("spot", gap.missing)


class TestBuildRecommendation(unittest.TestCase):
    def test_happy_path_stock_levels_and_inactive(self):
        raw = _levels()
        sig = Stage1Signal.from_dict(raw)
        rec = build_recommendation(raw, _passed_result(sig))

        self.assertEqual(rec.entry, 2.20)  # option ask
        self.assertEqual(rec.stop_loss, 185.0)  # stock VWAP stop
        self.assertEqual(rec.targets, (192.0, 195.5, 199.0))
        self.assertAlmostEqual(rec.stop_distance_pct, 3.5 / 188.5, places=6)
        self.assertEqual(rec.reward_risk, 1.0)
        self.assertEqual(rec.reward_risk_targets, (1.0, 2.0, 3.0))
        self.assertIn(rec.contract_quality, ("A", "B", "C"))
        self.assertFalse(rec.trading_active)
        self.assertEqual(rec.inactive_reason, INACTIVE_REASON)
        # stop_distance_pct must appear in the serialized output
        self.assertIn("stop_distance_pct", rec.to_dict())
        self.assertAlmostEqual(
            rec.to_dict()["stop_distance_pct"], rec.stop_distance_pct, places=6
        )

    def test_final_grade_ignores_reward_risk(self):
        """final_grade = weaker(strength, contract_quality) only — not R:R."""
        quote = dict(
            bid=2.17,
            ask=2.20,
            spread=0.03,
            premium=2.185,
            open_interest=8000,
        )
        raw_a = _levels(strength="A", spot=100.0, vwap=98.0, stock_stop=98.0)
        raw_d = _levels(strength="D", spot=100.0, vwap=98.0, stock_stop=98.0)
        sig_a = Stage1Signal.from_dict(raw_a)
        sig_d = Stage1Signal.from_dict(raw_d)
        rec_a = build_recommendation(raw_a, _passed_result(sig_a, **quote))
        rec_d = build_recommendation(raw_d, _passed_result(sig_d, **quote))
        self.assertEqual(rec_a.reward_risk, rec_d.reward_risk)
        self.assertEqual(rec_a.stop_distance_pct, rec_d.stop_distance_pct)
        self.assertEqual(rec_a.final_grade, "A")
        self.assertEqual(rec_d.final_grade, "D")

    def test_tiny_extension_rejected(self):
        raw = _levels(spot=100.0, vwap=99.9, stock_stop=99.9)
        sig = Stage1Signal.from_dict(raw)
        with self.assertRaises(RecommendationError) as ctx:
            build_recommendation(raw, _passed_result(sig))
        self.assertIn("spot_vwap_distance_too_small", str(ctx.exception))

    def test_final_grade_capped_by_weaker_signal(self):
        raw = _levels(strength="D")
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

    def test_final_grade_contract_quality_never_d(self):
        raw = _levels(strength="A")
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
        raw = _levels()
        sig = Stage1Signal.from_dict(raw)
        res = Stage2ContractResult.fail_result(sig, "spread_too_wide")
        with self.assertRaises(RecommendationError):
            build_recommendation(raw, res)

    def test_to_dict_roundtrip(self):
        raw = _levels()
        sig = Stage1Signal.from_dict(raw)
        rec = build_recommendation(raw, _passed_result(sig))
        self.assertEqual(rec.from_dict(rec.to_dict()).to_dict(), rec.to_dict())

    def test_level_fixtures_produce_inactive_recs(self):
        rows = run_fixtures()
        # NVDA + AAPL pass; TSLA tiny extension skipped
        self.assertGreaterEqual(len(rows), 2)
        for rec in rows:
            self.assertFalse(rec.trading_active)
            self.assertEqual(rec.inactive_reason, INACTIVE_REASON)
            self.assertGreater(rec.stop_loss, 10)  # stock-scale, not premium-scale
            self.assertGreater(rec.targets[0], 10)

    def test_fixture_file_has_expected_fields(self):
        rows = load_stage1_level_fixtures()
        self.assertGreaterEqual(len(rows), 2)
        for row in rows:
            self.assertIn("spot", row)
            self.assertIn("vwap", row)
            self.assertIn("stock_stop", row)

    def test_fixtures_align_with_stage2_select(self):
        candidates = load_candidate_fixtures()
        for raw in load_stage1_level_fixtures():
            if abs(float(raw["spot"]) - float(raw["vwap"])) / float(raw["spot"]) < 0.0025:
                continue
            sig = Stage1Signal.from_dict(raw)
            result = select_contract(sig, candidates)
            if result.passed:
                rec = build_recommendation(raw, result)
                self.assertEqual(rec.signal_id, sig.signal_id)


if __name__ == "__main__":
    unittest.main()
