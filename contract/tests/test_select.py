"""Integration tests for Stage 2 select_contract + fixtures."""

from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from contract.gates import (  # noqa: E402
    FAIL_COMPLIANCE_NOT_PASS,
    FAIL_NO_CANDIDATES,
    FAIL_SIGNAL_NOT_ACTIONABLE,
    FAIL_SPREAD_TOO_WIDE,
    FAIL_ZERO_DTE,
)
from contract.models import (  # noqa: E402
    OptionCandidate,
    Stage1Signal,
    Stage2ContractResult,
)
from contract.select import (  # noqa: E402
    load_candidate_fixtures,
    load_stage1_fixtures,
    run_fixtures,
    select_contract,
)


def _long_nvda(**kw):
    base = dict(
        signal_id="NVDA:2025-11-15T10:15:00-05:00",
        symbol="NVDA",
        signal="long",
        strength="B",
        signal_time="2025-11-15T10:15:00-05:00",
        compliance_status="pass",
    )
    base.update(kw)
    return Stage1Signal(**base)


def _nvda_call(**kw):
    base = dict(
        underlying="NVDA",
        option_symbol="NVDA251121C00190000",
        right="call",
        strike=190.0,
        expiry="2025-11-21",
        bid=2.10,
        ask=2.20,
        volume=1200.0,
        open_interest=5400.0,
        underlying_price=188.5,
    )
    base.update(kw)
    return OptionCandidate(**base)


class TestSelectContract(unittest.TestCase):
    def test_pass_returns_contract_schema(self):
        result = select_contract(_long_nvda(), [_nvda_call()])
        self.assertTrue(result.passed)
        self.assertIsNone(result.fail_reason)
        payload = result.to_dict()
        self.assertEqual(payload["signal_id"], "NVDA:2025-11-15T10:15:00-05:00")
        self.assertEqual(payload["symbol"], "NVDA")
        c = payload["contract"]
        self.assertEqual(c["underlying"], "NVDA")
        self.assertEqual(c["right"], "call")
        self.assertEqual(c["expiry"], "2025-11-21")
        self.assertAlmostEqual(c["premium"], 2.15)
        self.assertAlmostEqual(c["spread"], 0.10)
        self.assertEqual(c["option_symbol"], "NVDA251121C00190000")

    def test_reject_wide_spread(self):
        result = select_contract(
            _long_nvda(),
            [_nvda_call(bid=1.00, ask=2.00, option_symbol="NVDA251121C00190001")],
        )
        self.assertFalse(result.passed)
        self.assertEqual(result.fail_reason, FAIL_SPREAD_TOO_WIDE)
        self.assertIsNone(result.contract)

    def test_reject_zero_dte(self):
        result = select_contract(
            _long_nvda(),
            [_nvda_call(expiry="2025-11-15", option_symbol="NVDA251115C00190000")],
        )
        self.assertFalse(result.passed)
        self.assertEqual(result.fail_reason, FAIL_ZERO_DTE)

    def test_skips_failing_candidate_picks_passing(self):
        wide = _nvda_call(bid=1.0, ask=2.0, option_symbol="BAD", open_interest=9000)
        good = _nvda_call(bid=2.05, ask=2.15, strike=192, option_symbol="GOOD")
        result = select_contract(_long_nvda(), [wide, good])
        self.assertTrue(result.passed)
        self.assertEqual(result.contract.option_symbol, "GOOD")

    def test_no_compensatory_scoring(self):
        # Excellent liquidity cannot rescue a too-wide spread.
        result = select_contract(
            _long_nvda(),
            [
                _nvda_call(
                    bid=1.0,
                    ask=2.5,
                    open_interest=50_000,
                    volume=50_000,
                    option_symbol="LIQUID_BUT_WIDE",
                )
            ],
        )
        self.assertFalse(result.passed)
        self.assertEqual(result.fail_reason, FAIL_SPREAD_TOO_WIDE)

    def test_signal_not_actionable(self):
        sig = _long_nvda(signal="none", strength="none")
        result = select_contract(sig, [_nvda_call()])
        self.assertEqual(result.fail_reason, FAIL_SIGNAL_NOT_ACTIONABLE)

    def test_compliance_pending(self):
        sig = _long_nvda(
            compliance_status="pending",
            compliance_reason="review",
            strength="none",
        )
        result = select_contract(sig, [_nvda_call()])
        self.assertEqual(result.fail_reason, FAIL_COMPLIANCE_NOT_PASS)

    def test_no_candidates(self):
        result = select_contract(_long_nvda(), [])
        self.assertEqual(result.fail_reason, FAIL_NO_CANDIDATES)

    def test_short_selects_put(self):
        sig = Stage1Signal(
            signal_id="AAPL:2025-11-15T10:15:00-05:00",
            symbol="AAPL",
            signal="short",
            strength="C",
            signal_time="2025-11-15T10:15:00-05:00",
            compliance_status="pass",
        )
        put = OptionCandidate(
            underlying="AAPL",
            option_symbol="AAPL251121P00220000",
            right="put",
            strike=220,
            expiry="2025-11-21",
            bid=1.85,
            ask=1.95,
            volume=900,
            open_interest=3200,
            underlying_price=225.0,
        )
        call = OptionCandidate(
            underlying="AAPL",
            option_symbol="AAPL251121C00220000",
            right="call",
            strike=220,
            expiry="2025-11-21",
            bid=1.85,
            ask=1.95,
            volume=900,
            open_interest=3200,
            underlying_price=225.0,
        )
        result = select_contract(sig, [call, put])
        self.assertTrue(result.passed)
        self.assertEqual(result.contract.right, "put")

    def test_dict_inputs_accepted(self):
        result = select_contract(
            {
                "signal_id": "NVDA:2025-11-15T10:15:00-05:00",
                "symbol": "NVDA",
                "signal": "long",
                "strength": "B",
                "signal_time": "2025-11-15T10:15:00-05:00",
                "compliance_status": "pass",
            },
            [
                {
                    "underlying": "NVDA",
                    "option_symbol": "NVDA251121C00190000",
                    "right": "call",
                    "strike": 190,
                    "expiry": "2025-11-21",
                    "bid": 2.10,
                    "ask": 2.20,
                    "volume": 1200,
                    "open_interest": 5400,
                    "underlying_price": 188.5,
                }
            ],
        )
        self.assertTrue(result.passed)


class TestFixtures(unittest.TestCase):
    def test_fixture_signals_load(self):
        signals = load_stage1_fixtures()
        self.assertGreaterEqual(len(signals), 3)
        self.assertTrue(all(s.signal_id for s in signals))

    def test_fixture_candidates_load(self):
        cands = load_candidate_fixtures()
        self.assertGreaterEqual(len(cands), 3)

    def test_run_fixtures_shapes(self):
        results = run_fixtures()
        by_id = {r.signal_id: r for r in results}

        nvda = by_id["NVDA:2025-11-15T10:15:00-05:00"]
        self.assertTrue(nvda.passed)
        self.assertEqual(nvda.contract.option_symbol, "NVDA251121C00190000")

        aapl = by_id["AAPL:2025-11-15T10:15:00-05:00"]
        self.assertTrue(aapl.passed)
        self.assertEqual(aapl.contract.right, "put")

        tsla = by_id["TSLA:2025-11-15T10:15:00-05:00"]
        self.assertFalse(tsla.passed)
        # Prefer nearer 0DTE candidate fails first on zero_dte; far one fails expiry.
        # Preferred candidate is the 0DTE (closer to target prem mid) → zero_dte.
        self.assertEqual(tsla.fail_reason, FAIL_ZERO_DTE)

        amd = by_id["AMD:2025-11-15T10:15:00-05:00"]
        self.assertEqual(amd.fail_reason, FAIL_SIGNAL_NOT_ACTIONABLE)

        meta = by_id["META:2025-11-15T10:15:00-05:00"]
        self.assertEqual(meta.fail_reason, FAIL_COMPLIANCE_NOT_PASS)

        for r in results:
            payload = r.to_dict()
            json.dumps(payload)  # must be serializable
            self.assertIn("signal_id", payload)
            self.assertIn("passed", payload)
            self.assertIn("fail_reason", payload)
            self.assertIn("contract", payload)
            if payload["passed"]:
                self.assertIsNone(payload["fail_reason"])
                self.assertIsNotNone(payload["contract"])
            else:
                self.assertIsNotNone(payload["fail_reason"])
                self.assertIsNone(payload["contract"])

    def test_result_model_invariants(self):
        with self.assertRaises(ValueError):
            Stage2ContractResult(
                signal_id="x",
                symbol="NVDA",
                passed=True,
                fail_reason="spread_too_wide",
                contract=None,
            )


if __name__ == "__main__":
    unittest.main()
