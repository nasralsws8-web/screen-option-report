import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from stage_pipeline.session_gate import should_run

NY = ZoneInfo("America/New_York")


def ny(y, m, d, hh, mm):
    return datetime(y, m, d, hh, mm, tzinfo=NY)


class StageSessionGateTest(unittest.TestCase):
    def test_regular_day_in_session(self):
        self.assertTrue(should_run(ny(2026, 12, 23, 10, 3)))
        self.assertTrue(should_run(ny(2026, 12, 23, 9, 3)))

    def test_regular_day_last_run_after_close_allowed(self):
        self.assertTrue(should_run(ny(2026, 12, 23, 16, 3)))
        self.assertFalse(should_run(ny(2026, 12, 23, 16, 30)))

    def test_before_open_window(self):
        # 2026-12-24 03:43 ET dispatch wrote stale rows
        self.assertFalse(should_run(ny(2026, 12, 24, 3, 43)))

    def test_early_close_day_stops_after_close(self):
        self.assertTrue(should_run(ny(2026, 12, 24, 12, 48)))
        self.assertTrue(should_run(ny(2026, 12, 24, 13, 3)))
        # 2026-12-24 dispatches after 13:10 ET wrote quotes up to 183 min old
        self.assertFalse(should_run(ny(2026, 12, 24, 13, 18)))
        self.assertFalse(should_run(ny(2026, 12, 24, 15, 48)))

    def test_holiday_and_weekend_skipped(self):
        self.assertFalse(should_run(ny(2026, 12, 25, 10, 3)))
        self.assertFalse(should_run(ny(2026, 12, 26, 10, 3)))

    def test_utc_input(self):
        utc = datetime(2026, 12, 24, 20, 48, tzinfo=ZoneInfo("UTC"))  # 15:48 ET
        self.assertFalse(should_run(utc))

    def test_dispatch_without_force_runs_in_session_and_skips_outside(self):
        def dispatch_would_run(force: bool, when: datetime) -> bool:
            if force:
                return True
            return should_run(when)

        self.assertTrue(dispatch_would_run(False, ny(2026, 12, 23, 10, 3)))
        self.assertFalse(dispatch_would_run(False, ny(2026, 12, 23, 16, 30)))
        self.assertTrue(dispatch_would_run(True, ny(2026, 12, 23, 16, 30)))


if __name__ == "__main__":
    unittest.main()
