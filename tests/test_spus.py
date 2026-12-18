"""SPUS live Stage-1 compliance gate: on-list / off-list / stale / unavailable."""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SIGNAL_DIR = Path(__file__).resolve().parents[1] / "signal"
sys.path.insert(0, str(SIGNAL_DIR))

from live_stage1 import build_live_stage1_signal  # noqa: E402
from spus import (  # noqa: E402
    PROVISIONAL_PASS_REASON,
    REASON_LIST_STALE,
    REASON_LIST_UNAVAILABLE,
    REASON_NOT_IN_LIST,
    SpusListSnapshot,
    evaluate_freshness,
    load_spus_snapshot,
    parse_list_date,
    parse_spus_csv,
)
from vwap_signal import Bar  # noqa: E402

NY = ZoneInfo("America/New_York")

SAMPLE_CSV = """Date,Account,StockTicker,CUSIP,SecurityName,Shares,Price,MarketValue,Weightings,NetAssets,SharesOutstanding,CreationUnits
12/18/2026,SPUS,AAPL,037833100,Apple Inc,1,100,100,1%,1000,1,1
12/18/2026,SPUS,NVDA,67066G104,NVIDIA Corp,1,100,100,1%,1000,1,1
12/18/2026,SPUS,MSFT,594918104,Microsoft Corp,1,100,100,1%,1000,1,1
12/18/2026,SPUS,CASH,CASH,Cash,0,0,0,0%,1000,1,1
12/18/2026,SPUS,003654100CVR,003654100CVR,ABIOMED INC,1,0,0,0%,1000,1,1
"""


def _bars(signal_time: datetime) -> list[Bar]:
    bars = []
    base = signal_time.replace(hour=9, minute=35, second=0, microsecond=0)
    price = 100.0
    for i in range(10):
        ts = base.replace(minute=35 + i)
        bars.append(
            Bar(
                ts=ts,
                open=price,
                high=price + 0.5,
                low=price - 0.2,
                close=price + 0.3,
                volume=1000 + i * 50,
            )
        )
        price += 0.2
    return bars


class TestParse(unittest.TestCase):
    def test_parse_date_formats(self):
        self.assertEqual(parse_list_date("12/18/2026"), date(2026, 12, 18))
        self.assertEqual(parse_list_date("2026-12-18"), date(2026, 12, 18))

    def test_parse_tickers_filters_noise(self):
        as_of, tickers = parse_spus_csv(SAMPLE_CSV)
        self.assertEqual(as_of, date(2026, 12, 18))
        self.assertIn("AAPL", tickers)
        self.assertIn("NVDA", tickers)
        self.assertNotIn("CASH", tickers)
        self.assertTrue(all("CVR" not in t for t in tickers))


class TestFreshness(unittest.TestCase):
    def test_ok_within_35_days(self):
        status, reason = evaluate_freshness(
            date(2026, 12, 1), today=date(2026, 12, 19), max_age_days=35
        )
        self.assertEqual(status, "ok")
        self.assertIsNone(reason)

    def test_stale_over_35_days(self):
        status, reason = evaluate_freshness(
            date(2026, 10, 1), today=date(2026, 12, 19), max_age_days=35
        )
        self.assertEqual(status, "stale")
        self.assertEqual(reason, REASON_LIST_STALE)

    def test_unavailable_missing_date(self):
        status, reason = evaluate_freshness(None, today=date(2026, 12, 19))
        self.assertEqual(status, "unavailable")
        self.assertEqual(reason, REASON_LIST_UNAVAILABLE)


class TestLoadSnapshot(unittest.TestCase):
    def test_sparse_list_is_unavailable_not_mass_reject(self):
        snap = load_spus_snapshot(
            today=date(2026, 12, 19),
            csv_text=SAMPLE_CSV,
            source_url="fixture",
            min_equity_tickers=100,
        )
        self.assertEqual(snap.status, "unavailable")
        self.assertEqual(snap.membership("AAPL"), ("pending", REASON_LIST_UNAVAILABLE))
        self.assertEqual(snap.membership("META"), ("pending", REASON_LIST_UNAVAILABLE))

    def test_on_list_and_off_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap = load_spus_snapshot(
                today=date(2026, 12, 19),
                archive_dir=Path(tmp),
                csv_text=SAMPLE_CSV,
                source_url="fixture",
                min_equity_tickers=1,
            )
            self.assertEqual(snap.status, "ok")
            self.assertEqual(snap.membership("AAPL"), ("pass", PROVISIONAL_PASS_REASON))
            self.assertEqual(snap.membership("META"), ("fail", REASON_NOT_IN_LIST))
            archived = list(Path(tmp).glob("SPUS_2026-12-18.csv"))
            self.assertEqual(len(archived), 1)

    def test_stale_marks_all_pending(self):
        stale_csv = SAMPLE_CSV.replace("12/18/2026", "10/01/2026")
        snap = load_spus_snapshot(
            today=date(2026, 12, 19),
            csv_text=stale_csv,
            source_url="fixture",
            archive_dir=Path(tempfile.mkdtemp()),
            min_equity_tickers=1,
        )
        self.assertEqual(snap.status, "stale")
        for sym in ("AAPL", "NVDA", "META"):
            self.assertEqual(snap.membership(sym), ("pending", REASON_LIST_STALE))

    def test_unavailable_download(self):
        snap = load_spus_snapshot(
            today=date(2026, 12, 19),
            primary_url="https://example.invalid/missing.csv",
            fallback_url="https://example.invalid/missing2.csv",
            timeout=1.0,
        )
        self.assertEqual(snap.status, "unavailable")
        self.assertEqual(
            snap.membership("AAPL"), ("pending", REASON_LIST_UNAVAILABLE)
        )


class TestLiveStage1(unittest.TestCase):
    def test_on_list_records_list_metadata_and_arabic_reason(self):
        when = datetime(2026, 12, 18, 10, 15, tzinfo=NY)
        snap = SpusListSnapshot(
            as_of_date=date(2026, 12, 18),
            tickers=frozenset({"AAPL"}),
            source_url="fixture",
            fetched_at=when,
            raw_csv=SAMPLE_CSV,
            status="ok",
            reason=None,
        )
        signal = build_live_stage1_signal(
            symbol="AAPL",
            signal_time=when,
            bars=_bars(when),
            spus=snap,
            stock_quote_time=when,
            stock_quote_age_minutes=3.5,
        )
        self.assertEqual(signal["compliance_status"], "pass")
        self.assertEqual(signal["list_source"], "SPUS")
        self.assertEqual(signal["list_as_of_date"], "2026-12-18")
        self.assertIn(PROVISIONAL_PASS_REASON, signal["notes"])
        self.assertEqual(signal["stock_quote_age_minutes"], 3.5)
        self.assertIn("spot", signal)

    def test_off_list_fail_reason_code(self):
        when = datetime(2026, 12, 18, 10, 15, tzinfo=NY)
        snap = SpusListSnapshot(
            as_of_date=date(2026, 12, 18),
            tickers=frozenset({"AAPL"}),
            source_url="fixture",
            fetched_at=when,
            raw_csv=SAMPLE_CSV,
            status="ok",
            reason=None,
        )
        signal = build_live_stage1_signal(
            symbol="META",
            signal_time=when,
            bars=_bars(when),
            spus=snap,
        )
        self.assertEqual(signal["compliance_status"], "fail")
        self.assertEqual(signal["compliance_reason"], REASON_NOT_IN_LIST)
        self.assertEqual(signal["signal"], "none")
        self.assertEqual(signal["list_source"], "SPUS")

    def test_list_unavailable_never_compliant(self):
        when = datetime(2026, 12, 18, 10, 15, tzinfo=NY)
        snap = SpusListSnapshot(
            as_of_date=None,
            tickers=frozenset({"AAPL"}),
            source_url="fixture",
            fetched_at=when,
            raw_csv="",
            status="unavailable",
            reason=REASON_LIST_UNAVAILABLE,
        )
        signal = build_live_stage1_signal(
            symbol="AAPL",
            signal_time=when,
            bars=_bars(when),
            spus=snap,
        )
        self.assertEqual(signal["compliance_status"], "pending")
        self.assertEqual(signal["compliance_reason"], REASON_LIST_UNAVAILABLE)
        self.assertNotEqual(signal["compliance_status"], "pass")


if __name__ == "__main__":
    unittest.main()
