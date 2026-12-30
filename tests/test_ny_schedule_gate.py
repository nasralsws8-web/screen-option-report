"""Legacy workflow NYSE gate: holidays, early close, hours, and force dispatch."""

from __future__ import annotations

import importlib.util
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
GATE_PATH = ROOT / ".github" / "scripts" / "ny_schedule_gate.py"
WORKFLOWS = ROOT / ".github" / "workflows"

_SPEC = importlib.util.spec_from_file_location("ny_schedule_gate", GATE_PATH)
assert _SPEC and _SPEC.loader
gate = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(gate)

NY = ZoneInfo("America/New_York")

LEGACY_WORKFLOWS = {
    "run_screener.yml": "full_scan",
    "price_update.yml": "price_update",
    "run_stock_prebreakout.yml": "prebreakout",
    "eod_outcome.yml": "eod",
}


def ny(y, m, d, hh, mm):
    return datetime(y, m, d, hh, mm, tzinfo=NY)


def workflow_text(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


class TestNyScheduleGateCalendar(unittest.TestCase):
    def test_holiday_2027_01_01_skipped(self):
        when = ny(2027, 1, 1, 10, 0)
        for kind in gate.KINDS:
            self.assertFalse(gate.should_run(kind, when), msg=kind)
        self.assertFalse(gate.should_run("eod", ny(2027, 1, 1, 16, 30)))

    def test_early_close_2026_12_24(self):
        # Premarket / session still allowed; after 13:00 + 10m is not.
        self.assertTrue(gate.should_run("prebreakout", ny(2026, 12, 24, 8, 0)))
        self.assertTrue(gate.should_run("full_scan", ny(2026, 12, 24, 12, 48)))
        self.assertTrue(gate.should_run("price_update", ny(2026, 12, 24, 12, 48)))
        self.assertTrue(gate.should_run("full_scan", ny(2026, 12, 24, 13, 3)))
        self.assertTrue(gate.should_run("prebreakout", ny(2026, 12, 24, 13, 3)))
        self.assertFalse(gate.should_run("full_scan", ny(2026, 12, 24, 13, 18)))
        self.assertFalse(gate.should_run("price_update", ny(2026, 12, 24, 13, 18)))
        self.assertFalse(gate.should_run("prebreakout", ny(2026, 12, 24, 13, 18)))
        self.assertFalse(gate.should_run("full_scan", ny(2026, 12, 24, 15, 48)))
        # EOD anchors stay after the early close.
        self.assertTrue(gate.should_run("eod", ny(2026, 12, 24, 16, 30)))

    def test_after_the_close_skipped(self):
        # Regular close 16:00; late tolerance ends 16:10.
        self.assertTrue(gate.should_run("full_scan", ny(2026, 12, 23, 16, 3)))
        self.assertTrue(gate.should_run("price_update", ny(2026, 12, 23, 16, 3)))
        self.assertTrue(gate.should_run("prebreakout", ny(2026, 12, 23, 16, 3)))
        self.assertFalse(gate.should_run("full_scan", ny(2026, 12, 23, 16, 30)))
        self.assertFalse(gate.should_run("price_update", ny(2026, 12, 23, 16, 30)))
        self.assertFalse(gate.should_run("prebreakout", ny(2026, 12, 23, 16, 30)))
        self.assertFalse(gate.should_run("eod", ny(2026, 12, 23, 16, 0)))

    def test_weekend_skipped(self):
        when = ny(2026, 12, 26, 10, 0)  # Saturday
        for kind in gate.KINDS:
            self.assertFalse(gate.should_run(kind, when), msg=kind)
        self.assertFalse(gate.should_run("eod", ny(2026, 12, 26, 16, 30)))

    def test_regular_session_hours_unchanged_shape(self):
        self.assertFalse(gate.should_run("full_scan", ny(2026, 12, 23, 8, 5)))
        self.assertTrue(gate.should_run("full_scan", ny(2026, 12, 23, 9, 5)))
        self.assertFalse(gate.should_run("price_update", ny(2026, 12, 23, 9, 30)))
        self.assertTrue(gate.should_run("price_update", ny(2026, 12, 23, 10, 5)))
        self.assertTrue(gate.should_run("prebreakout", ny(2026, 12, 23, 8, 0)))
        self.assertFalse(gate.should_run("prebreakout", ny(2026, 12, 23, 7, 59)))
        self.assertTrue(gate.should_run("eod", ny(2026, 12, 23, 16, 30)))
        self.assertTrue(gate.should_run("eod", ny(2026, 12, 23, 17, 30)))


class TestForceDispatchBypass(unittest.TestCase):
    """force=true is a workflow_dispatch input; only that skips the gate."""

    def test_force_true_input_on_legacy_workflows(self):
        for name, kind in LEGACY_WORKFLOWS.items():
            yml = workflow_text(name)
            self.assertIn("workflow_dispatch:", yml, msg=name)
            self.assertIn("force:", yml, msg=name)
            self.assertIn("type: boolean", yml, msg=name)
            self.assertIn("default: false", yml, msg=name)
            self.assertIn('inputs.force }}" = "true"', yml, msg=name)
            self.assertIn(
                f"python .github/scripts/ny_schedule_gate.py --kind {kind}",
                yml,
                msg=name,
            )
            # Manual runs without force still execute the gate script.
            self.assertNotIn(
                'if [ "${{ github.event_name }}" = "workflow_dispatch" ]; then',
                yml,
                msg=name,
            )

    def test_force_true_is_the_only_bypass(self):
        holiday = ny(2027, 1, 1, 10, 0)
        self.assertFalse(gate.should_run("full_scan", holiday))

        def dispatch_would_run(force: bool, kind: str, when: datetime) -> bool:
            # Mirrors the workflow step: only dispatch + force skips the gate.
            if force:
                return True
            return gate.should_run(kind, when)

        self.assertTrue(dispatch_would_run(True, "full_scan", holiday))
        self.assertFalse(dispatch_would_run(False, "full_scan", holiday))
        self.assertFalse(gate.should_run("full_scan", holiday))


class TestPrebreakoutGithubSchedule(unittest.TestCase):
    def test_prebreakout_cron_is_new_york_until_close(self):
        yml = workflow_text("run_stock_prebreakout.yml")
        self.assertIn("timezone: America/New_York", yml)
        self.assertIn("cron: '*/15 8-15 * * 1-5'", yml)
        self.assertIn("cron: '0 16 * * 1-5'", yml)
        self.assertNotIn("cron: '*/15 8-15 * * 1-5'\n  workflow_dispatch:", yml)

    def test_screener_and_price_are_dispatch_only(self):
        screener = workflow_text("run_screener.yml")
        price = workflow_text("price_update.yml")
        self.assertNotIn("schedule:", screener)
        self.assertNotIn("schedule:", price)
        self.assertNotIn("cron:", screener)
        self.assertNotIn("cron:", price)
        self.assertIn("workflow_dispatch:", screener)
        self.assertIn("workflow_dispatch:", price)
        self.assertIn("cron-job.org", screener)
        self.assertIn("cron-job.org", price)
        self.assertNotIn("every 15m", screener)
        self.assertNotIn("Every 5 min", price)

    def test_github_schedules_kept_on_prebreakout_and_eod(self):
        pre = workflow_text("run_stock_prebreakout.yml")
        self.assertIn("schedule:", pre)
        self.assertIn("cron: '*/15 8-15 * * 1-5'", pre)
        self.assertIn("cron: '0 16 * * 1-5'", pre)
        eod = workflow_text("eod_outcome.yml")
        self.assertIn("cron: '30 16 * * 1-5'", eod)
        self.assertIn("cron: '30 17 * * 1-5'", eod)

    def test_stage_pipeline_workflow_untouched_by_this_gate(self):
        yml = workflow_text("run_stage_pipeline.yml")
        self.assertIn("python -m stage_pipeline.session_gate", yml)
        self.assertNotIn("ny_schedule_gate.py", yml)

    def test_prebreakout_has_own_concurrency_group(self):
        pre = workflow_text("run_stock_prebreakout.yml")
        self.assertIn("group: prebreakout-csv-writes", pre)
        self.assertNotIn("group: repo-csv-writes", pre)
        screener = workflow_text("run_screener.yml")
        price = workflow_text("price_update.yml")
        self.assertIn("group: repo-csv-writes", screener)
        self.assertIn("group: repo-csv-writes", price)
        self.assertNotIn("group: prebreakout-csv-writes", screener)
        self.assertNotIn("group: prebreakout-csv-writes", price)


if __name__ == "__main__":
    unittest.main()
