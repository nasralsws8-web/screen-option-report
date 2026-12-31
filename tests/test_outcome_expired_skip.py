"""Skip Yahoo lookups for expired contracts that already have a final result."""

import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from outcome_tracker import (  # noqa: E402
    enrich_expiry_option_premiums,
    enrich_market_exit_premiums,
    skip_expired_final_option_lookup,
)


def _row(**kw):
    today = datetime.now().date()
    row = {
        "date": (today - timedelta(days=20)).isoformat(),
        "ticker": "SPY",
        "direction": "CALL",
        "status": "tp1_hit",
        "entry_hit": True,
        "expiry": (today - timedelta(days=10)).isoformat(),
        "exit_date": (today - timedelta(days=12)).isoformat(),
        "premium": 2.45,
        "strike": 500.0,
        "exit_premium": 1.10,
        "exit_premium_source": "market",
        "option_pnl_pct": -55.1,
        "entry_stock": 498.0,
        "exit_stock": 505.0,
        "stop_stock": 490.0,
        "tp1_stock": 505.0,
        "tp2_stock": 510.0,
        "tp3_stock": 0,
        "expiry_premium": 0.40,
        "expiry_premium_source": "market",
        "option_pnl_expiry_pct": -83.67,
    }
    row.update(kw)
    return row


class TestSkipExpiredFinalLookups(unittest.TestCase):
    def tearDown(self):
        os.environ.pop("EOD_RUN", None)

    def test_already_final_expired_contracts_are_skipped(self):
        today = datetime.now().date()
        row = _row()
        self.assertTrue(skip_expired_final_option_lookup(row, today, eod=False))
        df = pd.DataFrame([row])
        with patch("outcome_tracker.market_option_quote") as quote:
            out_exit = enrich_market_exit_premiums(df.copy(), cache={})
            out_exp = enrich_expiry_option_premiums(df.copy(), hist_cache={}, cache={})
        quote.assert_not_called()
        self.assertEqual(float(out_exit.at[0, "exit_premium"]), 1.10)
        self.assertEqual(str(out_exit.at[0, "exit_premium_source"]), "market")
        self.assertEqual(float(out_exp.at[0, "expiry_premium"]), 0.40)
        self.assertEqual(str(out_exp.at[0, "status"]), "tp1_hit")

    def test_contract_expiring_today_is_not_skipped_before_result(self):
        today = datetime.now().date()
        row = _row(
            status="open",
            expiry=today.isoformat(),
            exit_date="",
            exit_premium=None,
            exit_premium_source="",
            option_pnl_pct=None,
            expiry_premium=None,
            expiry_premium_source="",
            option_pnl_expiry_pct=None,
        )
        self.assertFalse(skip_expired_final_option_lookup(row, today, eod=False))
        df = pd.DataFrame([row])
        with patch("outcome_tracker.market_option_quote", return_value=(1.25, "yahoo")) as quote:
            out = enrich_expiry_option_premiums(df, hist_cache={}, cache={})
        quote.assert_called()
        self.assertEqual(str(out.at[0, "status"]), "open")
        self.assertEqual(float(out.at[0, "expiry_premium"]), 1.25)

    def test_expired_without_recorded_result_gets_one_last_attempt(self):
        today = datetime.now().date()
        row = _row(
            status="expired",
            expiry=(today - timedelta(days=10)).isoformat(),
            expiry_premium=None,
            expiry_premium_source="",
            option_pnl_expiry_pct=None,
            exit_stock=None,
        )
        self.assertFalse(skip_expired_final_option_lookup(row, today, eod=False))
        df = pd.DataFrame([row])
        with patch("outcome_tracker.market_option_quote", return_value=(None, "")) as quote:
            first = enrich_expiry_option_premiums(df, hist_cache={}, cache={})
        self.assertEqual(quote.call_count, 1)
        self.assertTrue(
            pd.isna(first.at[0, "expiry_premium_source"])
            or first.at[0, "expiry_premium_source"] in ("", None)
        )
        self.assertEqual(str(first.at[0, "status"]), "expired")
        self.assertTrue(pd.isna(first.at[0, "expiry_premium"]) or first.at[0, "expiry_premium"] in ("", None))

        os.environ["EOD_RUN"] = "true"
        with patch("outcome_tracker.market_option_quote", return_value=(None, "")) as quote_eod:
            eod = enrich_expiry_option_premiums(first, hist_cache={}, cache={})
        self.assertEqual(quote_eod.call_count, 1)
        self.assertEqual(str(eod.at[0, "expiry_premium_source"]), "unavailable")
        self.assertEqual(str(eod.at[0, "status"]), "expired")

        os.environ.pop("EOD_RUN", None)
        with patch("outcome_tracker.market_option_quote") as quote2:
            second = enrich_expiry_option_premiums(eod, hist_cache={}, cache={})
        quote2.assert_not_called()
        self.assertEqual(str(second.at[0, "expiry_premium_source"]), "unavailable")
        self.assertEqual(len(second), 1)

    def test_session_stock_price_failure_does_not_change_row(self):
        today = datetime.now().date()
        row = _row(
            status="expired",
            expiry=(today - timedelta(days=1)).isoformat(),
            expiry_premium=None,
            expiry_premium_source="",
            option_pnl_expiry_pct=None,
        )
        df = pd.DataFrame([row])
        with patch("outcome_tracker.market_option_quote", return_value=(None, "")):
            out = enrich_expiry_option_premiums(df, hist_cache={}, cache={})
        self.assertTrue(
            pd.isna(out.at[0, "expiry_premium_source"])
            or out.at[0, "expiry_premium_source"] in ("", None)
        )
        self.assertTrue(pd.isna(out.at[0, "expiry_premium"]) or out.at[0, "expiry_premium"] in ("", None))
        self.assertEqual(str(out.at[0, "status"]), "expired")

        os.environ["EOD_RUN"] = "true"
        with patch("outcome_tracker.market_option_quote", return_value=(0.55, "theta")) as quote:
            eod = enrich_expiry_option_premiums(out, hist_cache={}, cache={})
        quote.assert_called()
        self.assertEqual(str(eod.at[0, "expiry_premium_source"]), "theta")
        self.assertEqual(float(eod.at[0, "expiry_premium"]), 0.55)

    def test_session_exit_lookup_uses_exit_price_not_expiry_price(self):
        today = datetime.now().date()
        missing_exit = _row(
            expiry=(today - timedelta(days=10)).isoformat(),
            expiry_premium=0.40,
            expiry_premium_source="market",
            exit_premium=None,
            exit_premium_source="",
        )
        df = pd.DataFrame([missing_exit])
        with patch("outcome_tracker.market_option_quote", return_value=(1.25, "yahoo")) as quote:
            out = enrich_market_exit_premiums(df, cache={})
        quote.assert_called()
        self.assertEqual(float(out.at[0, "exit_premium"]), 1.25)
        self.assertEqual(str(out.at[0, "exit_premium_source"]), "market")

        recorded_exit = _row(
            expiry=(today - timedelta(days=10)).isoformat(),
            expiry_premium=None,
            expiry_premium_source="",
            exit_premium=1.10,
            exit_premium_source="market",
        )
        df2 = pd.DataFrame([recorded_exit])
        with patch("outcome_tracker.market_option_quote") as quote2:
            kept = enrich_market_exit_premiums(df2, cache={})
        quote2.assert_not_called()
        self.assertEqual(float(kept.at[0, "exit_premium"]), 1.10)
        self.assertEqual(str(kept.at[0, "exit_premium_source"]), "market")


class TestEodThetaRefresh(unittest.TestCase):
    def tearDown(self):
        os.environ.pop("EOD_RUN", None)

    def test_eod_skips_theta_source(self):
        os.environ["EOD_RUN"] = "true"
        today = datetime.now().date()
        row = _row(
            expiry=(today - timedelta(days=1)).isoformat(),
            expiry_premium=0.40,
            expiry_premium_source="theta",
        )
        self.assertTrue(skip_expired_final_option_lookup(row, today, eod=True))
        df = pd.DataFrame([row])
        with patch("outcome_tracker.market_option_quote") as quote:
            enrich_expiry_option_premiums(df.copy(), hist_cache={}, cache={})
        quote.assert_not_called()

    def test_eod_retries_market_intrinsic_and_estimate(self):
        os.environ["EOD_RUN"] = "true"
        today = datetime.now().date()
        for source in ("market", "intrinsic", "estimate"):
            row = _row(
                expiry=(today - timedelta(days=2)).isoformat(),
                expiry_premium=0.40,
                expiry_premium_source=source,
            )
            self.assertFalse(
                skip_expired_final_option_lookup(row, today, eod=True),
                source,
            )
            df = pd.DataFrame([row])
            with patch("outcome_tracker.market_option_quote", return_value=(0.55, "theta")) as quote:
                out = enrich_expiry_option_premiums(df, hist_cache={}, cache={})
            quote.assert_called()
            self.assertEqual(str(out.at[0, "expiry_premium_source"]), "theta")
            self.assertEqual(float(out.at[0, "expiry_premium"]), 0.55)

    def test_eod_failed_retry_keeps_recorded_result(self):
        os.environ["EOD_RUN"] = "true"
        today = datetime.now().date()
        expiry = today - timedelta(days=2)
        row = _row(
            expiry=expiry.isoformat(),
            expiry_premium=0.40,
            expiry_premium_source="market",
            option_pnl_expiry_pct=-83.67,
        )
        df = pd.DataFrame([row])
        hist = pd.DataFrame({"Close": [505.0]}, index=pd.to_datetime([expiry.isoformat()]))
        with patch("outcome_tracker.market_option_quote", return_value=(None, "")) as quote:
            out = enrich_expiry_option_premiums(df, hist_cache={"SPY": hist}, cache={})
        quote.assert_called()
        self.assertEqual(str(out.at[0, "expiry_premium_source"]), "market")
        self.assertEqual(float(out.at[0, "expiry_premium"]), 0.40)
        self.assertEqual(float(out.at[0, "option_pnl_expiry_pct"]), -83.67)
        self.assertEqual(str(out.at[0, "status"]), "tp1_hit")
        self.assertFalse(skip_expired_final_option_lookup(out.iloc[0], today, eod=True))

    def test_eod_still_retries_on_day_3(self):
        os.environ["EOD_RUN"] = "true"
        today = datetime.now().date()
        row = _row(
            expiry=(today - timedelta(days=3)).isoformat(),
            expiry_premium=0.40,
            expiry_premium_source="estimate",
        )
        self.assertFalse(skip_expired_final_option_lookup(row, today, eod=True))
        df = pd.DataFrame([row])
        with patch("outcome_tracker.market_option_quote", return_value=(0.55, "theta")) as quote:
            out = enrich_expiry_option_premiums(df, hist_cache={}, cache={})
        quote.assert_called()
        self.assertEqual(str(out.at[0, "expiry_premium_source"]), "theta")

    def test_eod_stops_retry_after_3_days(self):
        os.environ["EOD_RUN"] = "true"
        today = datetime.now().date()
        row = _row(
            expiry=(today - timedelta(days=4)).isoformat(),
            expiry_premium=0.40,
            expiry_premium_source="intrinsic",
            option_pnl_expiry_pct=-83.67,
        )
        self.assertTrue(skip_expired_final_option_lookup(row, today, eod=True))
        df = pd.DataFrame([row])
        with patch("outcome_tracker.market_option_quote") as quote:
            out = enrich_expiry_option_premiums(df, hist_cache={}, cache={})
        quote.assert_not_called()
        self.assertEqual(str(out.at[0, "expiry_theta_refresh"]), "stopped")
        self.assertEqual(str(out.at[0, "expiry_premium_source"]), "intrinsic")
        self.assertEqual(float(out.at[0, "expiry_premium"]), 0.40)
        self.assertEqual(float(out.at[0, "option_pnl_expiry_pct"]), -83.67)
        self.assertEqual(str(out.at[0, "status"]), "tp1_hit")
        self.assertEqual(len(out), 1)

        with patch("outcome_tracker.market_option_quote") as quote2:
            again = enrich_expiry_option_premiums(out, hist_cache={}, cache={})
        quote2.assert_not_called()
        self.assertEqual(str(again.at[0, "expiry_theta_refresh"]), "stopped")

    def test_eod_stock_price_failure_inside_window_does_not_mark_unavailable(self):
        os.environ["EOD_RUN"] = "true"
        today = datetime.now().date()
        row = _row(
            status="expired",
            expiry=(today - timedelta(days=1)).isoformat(),
            expiry_premium=None,
            expiry_premium_source="",
            option_pnl_expiry_pct=None,
        )
        df = pd.DataFrame([row])
        with patch("outcome_tracker.market_option_quote", return_value=(None, "")) as quote:
            out = enrich_expiry_option_premiums(df, hist_cache={}, cache={})
        quote.assert_called()
        self.assertTrue(
            pd.isna(out.at[0, "expiry_premium_source"])
            or out.at[0, "expiry_premium_source"] in ("", None)
        )

    def test_eod_skips_old_intrinsic_exit(self):
        os.environ["EOD_RUN"] = "true"
        today = datetime.now().date()
        row = _row(
            exit_date=(today - timedelta(days=4)).isoformat(),
            exit_premium=0.40,
            exit_premium_source="intrinsic",
            option_pnl_pct=-83.67,
        )
        df = pd.DataFrame([row])
        with patch("outcome_tracker.market_option_quote") as quote:
            out = enrich_market_exit_premiums(df, cache={})
        quote.assert_not_called()
        self.assertEqual(float(out.at[0, "exit_premium"]), 0.40)
        self.assertEqual(str(out.at[0, "exit_premium_source"]), "intrinsic")

    def test_eod_marks_unavailable_after_3_day_window(self):
        os.environ["EOD_RUN"] = "true"
        today = datetime.now().date()
        row = _row(
            status="expired",
            expiry=(today - timedelta(days=4)).isoformat(),
            expiry_premium=None,
            expiry_premium_source="",
            option_pnl_expiry_pct=None,
        )
        df = pd.DataFrame([row])
        with patch("outcome_tracker.market_option_quote", return_value=(None, "")) as quote:
            out = enrich_expiry_option_premiums(df, hist_cache={}, cache={})
        quote.assert_called()
        self.assertEqual(str(out.at[0, "expiry_premium_source"]), "unavailable")
        self.assertEqual(str(out.at[0, "status"]), "expired")
        self.assertEqual(len(out), 1)


if __name__ == "__main__":
    unittest.main()
