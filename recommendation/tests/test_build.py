"""End-to-end Stage3Recommendation build cases."""

from __future__ import annotations

import unittest

from contract.models import Stage1Signal, Stage2Contract, Stage2ContractResult
from contract.select import load_candidate_fixtures, load_stage1_fixtures, select_contract

from recommendation.build import RecommendationError, build_recommendation, run_fixtures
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


class TestBuildRecommendation(unittest.TestCase):
    def test_happy_path_numbers_and_inactive(self):
        sig = _signal(strength="B")
        res = _passed_result(sig)
        rec = build_recommendation(sig, res)

        self.assertEqual(rec.signal_id, sig.signal_id)
        self.assertEqual(rec.symbol, "NVDA")
        self.assertEqual(rec.option_symbol, "NVDA251121C00190000")
        self.assertEqual(rec.right, "call")
        self.assertEqual(rec.strike, 190.0)
        self.assertEqual(rec.expiry, "2025-11-21")
        self.assertEqual(rec.entry, 2.20)
        self.assertEqual(rec.stop_loss, 1.10)
        self.assertEqual(rec.targets, (3.3, 4.4, 5.5))
        self.assertEqual(rec.reward_risk, 1.0)
        self.assertEqual(rec.reward_risk_targets, (1.0, 2.0, 3.0))
        self.assertEqual(rec.signal_strength, "B")
        self.assertIn(rec.contract_quality, ("A", "B", "C", "D"))
        self.assertEqual(rec.final_grade, "B")  # weaker of B and contract (≥B for this quote)
        # Contract quality for this quote: spread~4.5%→B, OI→A, prem→A → B; weaker(B,B)=B
        self.assertEqual(rec.contract_quality, "B")
        self.assertFalse(rec.trading_active)
        self.assertEqual(rec.inactive_reason, INACTIVE_REASON)

    def test_final_grade_capped_by_weaker_signal(self):
        sig = _signal(strength="D")
        # Strong contract (tight spread, high OI, mid premium)
        res = _passed_result(
            sig,
            bid=2.17,
            ask=2.20,
            spread=0.03,
            premium=2.185,
            open_interest=8000,
        )
        rec = build_recommendation(sig, res)
        self.assertEqual(rec.contract_quality, "A")
        self.assertEqual(rec.final_grade, "D")

    def test_final_grade_capped_by_weaker_contract(self):
        sig = _signal(strength="A")
        res = _passed_result(
            sig,
            bid=2.00,
            ask=2.20,
            spread=0.20,
            premium=2.10,
            open_interest=9000,
        )
        rec = build_recommendation(sig, res)
        self.assertEqual(rec.contract_quality, "D")
        self.assertEqual(rec.final_grade, "D")

    def test_rejects_failed_stage2(self):
        sig = _signal()
        res = Stage2ContractResult.fail_result(sig, "spread_too_wide")
        with self.assertRaises(RecommendationError):
            build_recommendation(sig, res)

    def test_rejects_signal_id_mismatch(self):
        sig = _signal()
        other = _signal(signal_id="AAPL:2025-11-15T10:15:00-05:00", symbol="AAPL")
        res = _passed_result(other)
        with self.assertRaises(RecommendationError):
            build_recommendation(sig, res)

    def test_rejects_none_strength(self):
        sig = _signal(strength="none", signal="long")
        res = _passed_result(sig)
        with self.assertRaises(RecommendationError):
            build_recommendation(sig, res)

    def test_rejects_non_actionable_signal(self):
        sig = _signal(signal="none", strength="none")
        res = _passed_result(sig)
        with self.assertRaises(RecommendationError):
            build_recommendation(sig, res)

    def test_rejects_pending_compliance(self):
        sig = _signal(compliance_status="pending", compliance_reason="review")
        res = _passed_result(sig)
        with self.assertRaises(RecommendationError):
            build_recommendation(sig, res)

    def test_accepts_dict_inputs(self):
        sig = _signal()
        res = _passed_result(sig)
        rec = build_recommendation(sig.to_dict(), res.to_dict())
        self.assertEqual(rec.entry, 2.20)
        self.assertFalse(rec.trading_active)

    def test_to_dict_roundtrip(self):
        sig = _signal()
        rec = build_recommendation(sig, _passed_result(sig))
        again = rec.from_dict(rec.to_dict())
        self.assertEqual(again.to_dict(), rec.to_dict())

    def test_fixture_passes_produce_inactive_recs(self):
        rows = run_fixtures()
        self.assertGreaterEqual(len(rows), 1)
        for rec in rows:
            self.assertFalse(rec.trading_active)
            self.assertEqual(rec.inactive_reason, INACTIVE_REASON)
            self.assertIn(rec.final_grade, ("A", "B", "C", "D"))
            self.assertGreater(rec.entry, 0)
            self.assertLess(rec.stop_loss, rec.entry)
            self.assertEqual(len(rec.targets), 3)

    def test_fixture_alignment_with_stage2_select(self):
        """Only Stage2 passes become recommendations; count matches select."""
        signals = load_stage1_fixtures()
        candidates = load_candidate_fixtures()
        passes = [select_contract(s, candidates) for s in signals]
        n_pass = sum(1 for r in passes if r.passed)
        self.assertEqual(len(run_fixtures()), n_pass)


if __name__ == "__main__":
    unittest.main()
