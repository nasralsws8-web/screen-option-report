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
        session = ny(2026, 12, 23, 10, 0)
        after_close = ny(2026, 12, 23, 18, 0)
        self.assertFalse(gate.should_run("full_scan", holiday))

        def dispatch_would_run(force: bool, kind: str, when: datetime) -> bool:
            # Mirrors the workflow step: only dispatch + force skips the gate.
            if force:
                return True
            return gate.should_run(kind, when)

        self.assertTrue(dispatch_would_run(True, "full_scan", holiday))
        self.assertFalse(dispatch_would_run(False, "full_scan", holiday))
        self.assertFalse(gate.should_run("full_scan", holiday))
        # workflow_dispatch without force still follows the NYSE session.
        self.assertTrue(dispatch_would_run(False, "full_scan", session))
        self.assertFalse(dispatch_would_run(False, "full_scan", after_close))
        self.assertTrue(dispatch_would_run(True, "full_scan", after_close))


CLOCK_WORKFLOWS = (
    "run_screener.yml",
    "price_update.yml",
    "run_stock_prebreakout.yml",
    "eod_outcome.yml",
    "run_stage_pipeline.yml",
)


class TestCronJobOrgDispatchOnly(unittest.TestCase):
    def test_clock_workflows_have_no_github_schedule(self):
        for name in CLOCK_WORKFLOWS:
            yml = workflow_text(name)
            self.assertNotIn("schedule:", yml, msg=name)
            self.assertNotIn("cron:", yml, msg=name)
            self.assertIn("workflow_dispatch:", yml, msg=name)
            self.assertIn("force:", yml, msg=name)
            self.assertIn("cron-job.org", yml, msg=name)

    def test_screener_and_price_stay_dispatch_only(self):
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

    def test_dispatch_without_force_still_runs_session_gate(self):
        for name, kind in LEGACY_WORKFLOWS.items():
            yml = workflow_text(name)
            self.assertIn(
                f"python .github/scripts/ny_schedule_gate.py --kind {kind}",
                yml,
                msg=name,
            )
            self.assertIn('inputs.force }}" = "true"', yml, msg=name)
            self.assertNotIn(
                'if [ "${{ github.event_name }}" = "workflow_dispatch" ]; then',
                yml,
                msg=name,
            )
        stage = workflow_text("run_stage_pipeline.yml")
        self.assertIn("python -m stage_pipeline.session_gate", stage)
        self.assertIn('inputs.force }}" = "true"', stage)
        self.assertNotIn(
            'if [ "${{ github.event_name }}" = "workflow_dispatch" ]; then',
            stage,
        )

    def test_dispatch_without_force_runs_in_session_and_skips_outside(self):
        def dispatch_would_run(force: bool, kind: str, when: datetime) -> bool:
            if force:
                return True
            return gate.should_run(kind, when)

        self.assertTrue(dispatch_would_run(False, "full_scan", ny(2026, 12, 23, 9, 0)))
        self.assertTrue(dispatch_would_run(False, "price_update", ny(2026, 12, 23, 10, 14)))
        self.assertTrue(dispatch_would_run(False, "prebreakout", ny(2026, 12, 23, 8, 4)))
        self.assertTrue(dispatch_would_run(False, "eod", ny(2026, 12, 23, 16, 30)))
        self.assertFalse(dispatch_would_run(False, "full_scan", ny(2026, 12, 23, 18, 0)))
        self.assertFalse(dispatch_would_run(False, "price_update", ny(2026, 12, 23, 9, 30)))
        self.assertFalse(dispatch_would_run(False, "prebreakout", ny(2026, 12, 23, 7, 59)))
        self.assertFalse(dispatch_would_run(False, "eod", ny(2026, 12, 23, 16, 0)))

    def test_stage_pipeline_workflow_keeps_its_own_session_gate(self):
        yml = workflow_text("run_stage_pipeline.yml")
        self.assertIn("python -m stage_pipeline.session_gate", yml)
        self.assertNotIn("ny_schedule_gate.py", yml)

    def test_scheduling_doc_lists_live_cron_job_org_jobs(self):
        doc = (ROOT / "docs" / "SCHEDULING.md").read_text(encoding="utf-8")
        self.assertIn("cron-job.org", doc)
        self.assertIn("America/New_York", doc)
        self.assertIn("2027-03-24", doc)
        self.assertIn("workflow_dispatch", doc)
        self.assertIn("`main`", doc)
        for job, filename, cron in (
            ("Screener - 9am", "run_screener.yml", "0,15,30,45 9 * * 1-5"),
            ("Screener - day", "run_screener.yml", "0,30 10-15 * * 1-5"),
            ("Screener - close", "run_screener.yml", "0 16 * * 1-5"),
            ("Price update", "price_update.yml", "14,44 10-15 * * 1-5"),
            ("Pre-Breakout", "run_stock_prebreakout.yml", "4,19,34,49 8-15 * * 1-5"),
            ("Pre-Breakout - close", "run_stock_prebreakout.yml", "4 16 * * 1-5"),
            ("EOD", "eod_outcome.yml", "30 16,17 * * 1-5"),
            ("trading pipeline", "run_stage_pipeline.yml", "3,18,33,48 9-15 * * 1-5"),
            ("Stage pipeline - close", "run_stage_pipeline.yml", "3 16 * * 1-5"),
        ):
            self.assertIn(job, doc)
            self.assertIn(filename, doc)
            self.assertIn(cron, doc)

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
