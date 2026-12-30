"""Stage 4 tracking: actual bid/ask, no mid fill, untrusted rows excluded."""

import json
import os
import tempfile
import unittest

from tracking.log import load_rows, log_recommendation, update_outcome
from tracking.performance import summarize
from tracking.rows import option_return_pct
from tracking.trust import (
    EXCLUSION_CROSSED,
    EXCLUSION_ESTIMATED,
    EXCLUSION_NON_POSITIVE,
    EXCLUSION_UNTRUSTED,
    assess_prices,
)


SIGNAL = "NVDA:2026-11-10T10:15:00-05:00"
WHEN = "2026-11-10T10:15:00-05:00"
LATER = "2026-11-10T15:45:00-05:00"


class TestTrust(unittest.TestCase):
    def test_real_bid_ask_is_trusted(self):
        trusted, reason = assess_prices(spot=190.5, bid=2.10, ask=2.20, premium_quality="market")
        self.assertTrue(trusted)
        self.assertIsNone(reason)

    def test_zero_bid_ask_is_last_only_estimate(self):
        trusted, reason = assess_prices(
            spot=487.2,
            bid=0,
            ask=0,
            premium_quality="estimate",
            quality_note="Bid/Ask صفر — تقدير من Last فقط",
        )
        self.assertFalse(trusted)
        self.assertEqual(reason, EXCLUSION_ESTIMATED)

    def test_unreliable_mark_excluded(self):
        trusted, reason = assess_prices(
            spot=200,
            bid=1.4,
            ask=1.6,
            premium_quality="unreliable",
            quality_note="انحراف BS عن mid السوق 66%",
        )
        self.assertFalse(trusted)
        self.assertEqual(reason, EXCLUSION_UNTRUSTED)

    def test_crossed_quote_not_trusted(self):
        trusted, reason = assess_prices(spot=100, bid=2.4, ask=2.1)
        self.assertFalse(trusted)
        self.assertEqual(reason, EXCLUSION_CROSSED)

    def test_non_positive_spot(self):
        trusted, reason = assess_prices(spot=0, bid=1, ask=1.1)
        self.assertFalse(trusted)
        self.assertEqual(reason, EXCLUSION_NON_POSITIVE)


class TestLog(unittest.TestCase):
    def test_stores_bid_and_ask_not_their_mid(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "log.jsonl")
            row = log_recommendation(
                path,
                signal_id=SIGNAL,
                signal_time=WHEN,
                spot=190.5,
                bid=2.10,
                ask=2.20,
                premium_quality="market",
                logged_at=WHEN,
            )
            self.assertEqual(row["option_bid_at_signal"], 2.10)
            self.assertEqual(row["option_ask_at_signal"], 2.20)
            self.assertNotIn("mid", row)
            self.assertEqual(row["entry_reference"], "ask")
            self.assertTrue(row["prices_trusted"])
            self.assertIsNone(row["exclusion_reason"])
            self.assertEqual(row["outcome"], "open")
            self.assertTrue(row["signal_time"].endswith("-05:00"))
            with open(path, encoding="utf-8") as handle:
                saved = json.loads(handle.read().strip())
            self.assertEqual(saved["signal_id"], SIGNAL)

    def test_rejects_naive_timestamp(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "log.jsonl")
            with self.assertRaises(ValueError):
                log_recommendation(
                    path,
                    signal_id=SIGNAL,
                    signal_time="2026-11-10T10:15:00",
                    spot=190,
                    bid=2.1,
                    ask=2.2,
                )

    def test_second_log_does_not_replace_signal_prices(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "log.jsonl")
            log_recommendation(
                path,
                signal_id=SIGNAL,
                signal_time=WHEN,
                spot=190,
                bid=2.10,
                ask=2.20,
                premium_quality="market",
                logged_at=WHEN,
            )
            again = log_recommendation(
                path,
                signal_id=SIGNAL,
                signal_time=LATER,
                spot=210,
                bid=0,
                ask=0,
                premium_quality="estimate",
                logged_at=LATER,
            )
            self.assertEqual(again["option_ask_at_signal"], 2.20)
            self.assertEqual(again["spot_at_signal"], 190)
            self.assertEqual(len(load_rows(path)), 1)

    def test_outcome_uses_later_bid_against_entry_ask(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "log.jsonl")
            log_recommendation(
                path,
                signal_id=SIGNAL,
                signal_time=WHEN,
                spot=190,
                bid=2.10,
                ask=2.20,
                premium_quality="market",
                logged_at=WHEN,
            )
            # A mid of 2.15 would be a loss versus a 2.40 bid? No:
            # entry is the ask 2.20. Selling at bid 2.40 is a win.
            # Selling at bid 1.00 is a loss. Mid is never consulted.
            won = update_outcome(
                path,
                SIGNAL,
                observed_at=LATER,
                exit_bid=2.40,
                exit_spot=195,
            )
            self.assertEqual(won["outcome"], "win")
            self.assertAlmostEqual(won["option_return_pct"], option_return_pct(2.20, 2.40))
            self.assertEqual(won["option_ask_at_signal"], 2.20)
            lost = update_outcome(
                path,
                SIGNAL,
                observed_at="2026-11-11T10:00:00-05:00",
                exit_bid=1.00,
                exit_spot=180,
            )
            self.assertEqual(lost["outcome"], "loss")
            self.assertEqual(len(lost["observations"]), 2)
            self.assertEqual(lost["observations"][0]["outcome"], "win")

    def test_expired_keeps_label_and_still_records_bid_return(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "log.jsonl")
            log_recommendation(
                path,
                signal_id=SIGNAL,
                signal_time=WHEN,
                spot=100,
                bid=1.0,
                ask=1.1,
                premium_quality="market",
                logged_at=WHEN,
            )
            row = update_outcome(
                path,
                SIGNAL,
                observed_at=LATER,
                outcome="expired",
                exit_bid=0.05,
            )
            self.assertEqual(row["outcome"], "expired")
            self.assertLess(row["option_return_pct"], 0)

    def test_close_without_exit_bid_drops_stale_bid_timing(self):
        # Seen 2026-12-28 (MRVL/MSFT calls): open observation had a bid with
        # exit_price_delayed=false, then the stock-stop close had no bid. The
        # closed row kept exit_price_delayed=false from the open observation.
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "log.jsonl")
            log_recommendation(
                path,
                signal_id=SIGNAL,
                signal_time=WHEN,
                spot=100,
                bid=2.0,
                ask=2.1,
                premium_quality="market",
                logged_at=WHEN,
            )
            update_outcome(
                path,
                SIGNAL,
                observed_at=LATER,
                outcome="open",
                exit_bid=2.0,
                exit_bid_observed_at=LATER,
                exit_price_delayed=False,
            )
            row = update_outcome(
                path,
                SIGNAL,
                observed_at="2026-11-11T10:00:00-05:00",
                outcome="loss",
                exit_bid=None,
                close_reason="stock_stop",
                level_hit_at="2026-11-11T09:55:00-05:00",
            )
            self.assertEqual(row["outcome"], "loss")
            self.assertIsNone(row["option_return_pct"])
            self.assertIsNone(row["exit_price_delayed"])
            self.assertNotIn("exit_bid_observed_at", row)
            self.assertNotIn("exit_bid_lag_minutes", row)
            # Open observation history is untouched.
            self.assertFalse(row["observations"][0]["exit_price_delayed"])


class TestPerformance(unittest.TestCase):
    def test_untrusted_win_does_not_enter_the_median(self):
        rows = [
            {
                "prices_trusted": True,
                "exclusion_reason": None,
                "outcome": "win",
                "option_return_pct": 20.0,
            },
            {
                "prices_trusted": True,
                "exclusion_reason": None,
                "outcome": "loss",
                "option_return_pct": -40.0,
            },
            {
                "prices_trusted": False,
                "exclusion_reason": EXCLUSION_ESTIMATED,
                "outcome": "win",
                "option_return_pct": 600.0,
            },
            {
                "prices_trusted": False,
                "exclusion_reason": EXCLUSION_UNTRUSTED,
                "outcome": "loss",
                "option_return_pct": -90.0,
            },
            {
                "prices_trusted": True,
                "exclusion_reason": None,
                "outcome": "open",
                "option_return_pct": None,
            },
        ]
        report = summarize(rows)
        self.assertEqual(report["trusted_closed_with_return"], 2)
        self.assertEqual(report["wins"], 1)
        self.assertEqual(report["median_option_return_pct"], -10.0)
        self.assertEqual(report["excluded_rows"], 2)
        self.assertEqual(report["excluded_by_reason"][EXCLUSION_ESTIMATED], 1)
        self.assertEqual(report["trusted_open"], 1)

    def test_logged_estimate_is_excluded_end_to_end(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "log.jsonl")
            log_recommendation(
                path,
                signal_id="MSFT:2026-12-01T04:22:00-05:00",
                signal_time="2026-12-01T04:22:00-05:00",
                spot=487.2,
                bid=0,
                ask=0,
                premium_quality="estimate",
                quality_note="Bid/Ask صفر — تقدير من Last فقط",
                logged_at="2026-12-01T04:22:00-05:00",
            )
            log_recommendation(
                path,
                signal_id=SIGNAL,
                signal_time=WHEN,
                spot=190,
                bid=2.1,
                ask=2.2,
                premium_quality="market",
                logged_at=WHEN,
            )
            update_outcome(path, SIGNAL, observed_at=LATER, exit_bid=1.5)
            from tracking.performance import performance_report

            report = performance_report(path)
            self.assertEqual(report["excluded_rows"], 1)
            self.assertEqual(report["trusted_closed_with_return"], 1)
            self.assertLess(report["median_option_return_pct"], 0)
            self.assertEqual(report["wins"], 0)


class TestOpenRecommendationSymbols(unittest.TestCase):
    def test_open_long_counts_symbol_regardless_of_later_short(self):
        from tracking.open_recs import open_recommendation_symbols

        with tempfile.TemporaryDirectory() as tmp:
            rec_path = os.path.join(tmp, "recs.jsonl")
            track_path = os.path.join(tmp, "tracking.jsonl")
            with open(rec_path, "w", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(
                        {
                            "signal_id": "AMD:long",
                            "symbol": "AMD",
                            "signal": "long",
                        }
                    )
                    + "\n"
                )
            log_recommendation(
                track_path,
                signal_id="AMD:long",
                signal_time=WHEN,
                spot=150,
                bid=2.1,
                ask=2.2,
                premium_quality="market",
                logged_at=WHEN,
            )
            symbols = open_recommendation_symbols(track_path, rec_path)
            self.assertEqual(symbols, {"AMD"})

    def test_closed_row_does_not_keep_symbol_open(self):
        from tracking.open_recs import open_recommendation_symbols

        with tempfile.TemporaryDirectory() as tmp:
            rec_path = os.path.join(tmp, "recs.jsonl")
            track_path = os.path.join(tmp, "tracking.jsonl")
            with open(rec_path, "w", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(
                        {
                            "signal_id": SIGNAL,
                            "symbol": "NVDA",
                            "signal": "long",
                        }
                    )
                    + "\n"
                )
            log_recommendation(
                track_path,
                signal_id=SIGNAL,
                signal_time=WHEN,
                spot=190,
                bid=2.1,
                ask=2.2,
                premium_quality="market",
                logged_at=WHEN,
            )
            update_outcome(
                track_path, SIGNAL, observed_at=LATER, outcome="win", exit_bid=3.0
            )
            self.assertEqual(
                open_recommendation_symbols(track_path, rec_path), set()
            )


if __name__ == "__main__":
    unittest.main()
