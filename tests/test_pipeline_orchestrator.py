"""Orchestrator smoke: SPUS fixture path without live Yahoo."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from recommendation.dedup import SKIP_OPEN_POSITION_SAME_SYMBOL
from stage_pipeline.run_stages import run_pipeline
from stage_pipeline.yahoo_fetch import QuoteTiming

NY = ZoneInfo("America/New_York")

SAMPLE_CSV = """Date,Account,StockTicker,CUSIP,SecurityName,Shares,Price,MarketValue,Weightings,NetAssets,SharesOutstanding,CreationUnits
12/18/2026,SPUS,AAPL,037833100,Apple Inc,1,100,100,1%,1000,1,1
12/18/2026,SPUS,NVDA,67066G104,NVIDIA Corp,1,100,100,1%,1000,1,1
12/18/2026,SPUS,AMD,007903107,Advanced Micro Devices,1,100,100,1%,1000,1,1
"""


class TestOrchestratorOffline(unittest.TestCase):
    def test_writes_signals_for_on_and_off_list(self):
        when = datetime(2026, 12, 18, 10, 15, tzinfo=NY)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            summary = run_pipeline(
                tickers=["AAPL", "META"],
                signal_time=when,
                scan_run_id="test-run",
                delay_between=0,
                signal_path=root / "signals.jsonl",
                contract_path=root / "contracts.jsonl",
                recommendation_path=root / "recs.jsonl",
                tracking_path=root / "tracking.jsonl",
                spus_csv_text=SAMPLE_CSV,
                fetch_market=False,
                archive_dir=root / "spus",
                min_equity_tickers=1,
            )
            self.assertEqual(summary["counts"]["signals"], 2)
            lines = (root / "signals.jsonl").read_text(encoding="utf-8").strip().splitlines()
            rows = [json.loads(x) for x in lines]
            by_sym = {r["symbol"]: r for r in rows}
            self.assertEqual(by_sym["AAPL"]["compliance_status"], "pass")
            self.assertIn("متوافق مبدئياً حسب SPUS", by_sym["AAPL"]["notes"])
            self.assertEqual(by_sym["AAPL"]["list_source"], "SPUS")
            self.assertEqual(by_sym["META"]["compliance_status"], "fail")
            self.assertEqual(by_sym["META"]["compliance_reason"], "not_in_SPUS_list")
            # No market → Stage2 fail / no recommendations.
            self.assertEqual(summary["counts"]["recommendations"], 0)
            contracts = [
                json.loads(x)
                for x in (root / "contracts.jsonl").read_text(encoding="utf-8").strip().splitlines()
            ]
            self.assertEqual(len(contracts), 2)
            self.assertTrue(all(c.get("passed") is False for c in contracts))

    def test_empty_tickers_still_creates_all_four_jsonl_files(self):
        """No signals written — all four outputs must still exist for git add."""
        when = datetime(2026, 12, 18, 10, 15, tzinfo=NY)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = {
                "signal": root / "signals.jsonl",
                "contract": root / "contracts.jsonl",
                "recommendation": root / "recs.jsonl",
                "tracking": root / "tracking.jsonl",
            }
            for p in paths.values():
                self.assertFalse(p.exists())
            summary = run_pipeline(
                tickers=[],
                signal_time=when,
                scan_run_id="empty-run",
                delay_between=0,
                signal_path=paths["signal"],
                contract_path=paths["contract"],
                recommendation_path=paths["recommendation"],
                tracking_path=paths["tracking"],
                spus_csv_text=SAMPLE_CSV,
                fetch_market=False,
                archive_dir=root / "spus",
                min_equity_tickers=1,
                follow_up=False,
            )
            self.assertEqual(summary["counts"]["signals"], 0)
            for name, path in paths.items():
                self.assertTrue(path.is_file(), f"{name} missing: {path}")
                self.assertEqual(path.read_text(encoding="utf-8"), "")

    def test_open_long_blocks_short_recommendation_same_symbol(self):
        """Open AMD long, then a short signal: write the signal, record no new rec."""
        when = datetime(2026, 12, 18, 10, 15, tzinfo=NY)
        open_sid = "AMD:2026-12-18T09:45:00-05:00"
        open_rec = {
            "signal_id": open_sid,
            "symbol": "AMD",
            "option_symbol": "AMD261224C00150000",
            "right": "call",
            "strike": 150.0,
            "expiry": "2026-12-24",
            "entry": 2.20,
            "stop_loss": 148.0,
            "targets": [152.0, 154.0, 156.0],
            "signal": "long",
            "signal_time": "2026-12-18T09:45:00-05:00",
        }
        open_track = {
            "signal_id": open_sid,
            "signal_time": "2026-12-18T09:45:00-05:00",
            "logged_at": "2026-12-18T09:45:00-05:00",
            "prices_trusted": True,
            "exclusion_reason": None,
            "spot_at_signal": 150.0,
            "option_bid_at_signal": 2.10,
            "option_ask_at_signal": 2.20,
            "outcome": "open",
        }
        short_signal = {
            "signal_id": "AMD:2026-12-18T10:15:00-05:00",
            "symbol": "AMD",
            "signal_time": "2026-12-18T10:15:00-05:00",
            "compliance_status": "pass",
            "signal": "short",
            "strength": "C",
            "vwap": 152.0,
            "stock_stop": 152.0,
            "spot": 150.0,
            "stock_target_1r": 148.0,
            "stock_target_2r": 146.0,
            "stock_target_3r": 144.0,
        }
        passing_put = {
            "underlying": "AMD",
            "option_symbol": "AMD261224P00150000",
            "right": "put",
            "strike": 150.0,
            "expiry": "2026-12-24",
            "bid": 2.10,
            "ask": 2.20,
            "volume": 1200,
            "open_interest": 5400,
            "underlying_price": 150.0,
        }
        timing = QuoteTiming(quote_time=when, age_minutes=1.0)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rec_path = root / "recs.jsonl"
            track_path = root / "tracking.jsonl"
            signal_path = root / "signals.jsonl"
            rec_path.write_text(json.dumps(open_rec) + "\n", encoding="utf-8")
            track_path.write_text(json.dumps(open_track) + "\n", encoding="utf-8")
            original_rec = rec_path.read_text(encoding="utf-8")
            original_track = track_path.read_text(encoding="utf-8")

            with patch(
                "stage_pipeline.run_stages.fetch_intraday_bars",
                return_value=([], timing, 150.0),
            ), patch(
                "stage_pipeline.run_stages.build_live_stage1_signal",
                return_value=short_signal,
            ), patch(
                "stage_pipeline.run_stages.fetch_option_candidates",
                return_value=[passing_put],
            ):
                summary = run_pipeline(
                    tickers=["AMD"],
                    signal_time=when,
                    scan_run_id="dedup-opposite",
                    delay_between=0,
                    signal_path=signal_path,
                    contract_path=root / "contracts.jsonl",
                    recommendation_path=rec_path,
                    tracking_path=track_path,
                    spus_csv_text=SAMPLE_CSV,
                    fetch_market=True,
                    archive_dir=root / "spus",
                    min_equity_tickers=1,
                    follow_up=False,
                )

            self.assertEqual(summary["counts"]["recommendations"], 0)
            self.assertEqual(summary["counts"]["skipped_new_rec"], 1)
            self.assertEqual(
                summary["symbols"][0]["skip_new_recommendation"],
                SKIP_OPEN_POSITION_SAME_SYMBOL,
            )

            signal_rows = [
                json.loads(line)
                for line in signal_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            self.assertEqual(signal_rows[0]["signal"], "short")
            self.assertEqual(signal_rows[0]["symbol"], "AMD")
            skip_rows = [
                row
                for row in signal_rows
                if row.get("event") == "skip_new_recommendation"
            ]
            self.assertEqual(len(skip_rows), 1)
            self.assertEqual(skip_rows[0]["reason"], SKIP_OPEN_POSITION_SAME_SYMBOL)

            self.assertEqual(rec_path.read_text(encoding="utf-8"), original_rec)
            self.assertEqual(track_path.read_text(encoding="utf-8"), original_track)
            tracked = json.loads(original_track)
            self.assertEqual(tracked["outcome"], "open")
            self.assertEqual(tracked["signal_id"], open_sid)

    def test_short_records_when_no_open_recommendation(self):
        """Control: the mocked short would record if the symbol were free."""
        when = datetime(2026, 12, 18, 10, 15, tzinfo=NY)
        short_signal = {
            "signal_id": "AMD:2026-12-18T10:15:00-05:00",
            "symbol": "AMD",
            "signal_time": "2026-12-18T10:15:00-05:00",
            "compliance_status": "pass",
            "signal": "short",
            "strength": "C",
            "vwap": 152.0,
            "stock_stop": 152.0,
            "spot": 150.0,
            "stock_target_1r": 148.0,
            "stock_target_2r": 146.0,
            "stock_target_3r": 144.0,
        }
        passing_put = {
            "underlying": "AMD",
            "option_symbol": "AMD261224P00150000",
            "right": "put",
            "strike": 150.0,
            "expiry": "2026-12-24",
            "bid": 2.10,
            "ask": 2.20,
            "volume": 1200,
            "open_interest": 5400,
            "underlying_price": 150.0,
        }
        timing = QuoteTiming(quote_time=when, age_minutes=1.0)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rec_path = root / "recs.jsonl"
            with patch(
                "stage_pipeline.run_stages.fetch_intraday_bars",
                return_value=([], timing, 150.0),
            ), patch(
                "stage_pipeline.run_stages.build_live_stage1_signal",
                return_value=short_signal,
            ), patch(
                "stage_pipeline.run_stages.fetch_option_candidates",
                return_value=[passing_put],
            ):
                summary = run_pipeline(
                    tickers=["AMD"],
                    signal_time=when,
                    scan_run_id="dedup-control",
                    delay_between=0,
                    signal_path=root / "signals.jsonl",
                    contract_path=root / "contracts.jsonl",
                    recommendation_path=rec_path,
                    tracking_path=root / "tracking.jsonl",
                    spus_csv_text=SAMPLE_CSV,
                    fetch_market=True,
                    archive_dir=root / "spus",
                    min_equity_tickers=1,
                    follow_up=False,
                )
            self.assertEqual(summary["counts"]["recommendations"], 1)
            recs = [
                json.loads(line)
                for line in rec_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0]["signal"], "short")


if __name__ == "__main__":
    unittest.main()
