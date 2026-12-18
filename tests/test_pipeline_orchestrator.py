"""Orchestrator smoke: SPUS fixture path without live Yahoo."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from stage_pipeline.run_stages import run_pipeline

NY = ZoneInfo("America/New_York")

SAMPLE_CSV = """Date,Account,StockTicker,CUSIP,SecurityName,Shares,Price,MarketValue,Weightings,NetAssets,SharesOutstanding,CreationUnits
12/18/2026,SPUS,AAPL,037833100,Apple Inc,1,100,100,1%,1000,1,1
12/18/2026,SPUS,NVDA,67066G104,NVIDIA Corp,1,100,100,1%,1000,1,1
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


if __name__ == "__main__":
    unittest.main()
