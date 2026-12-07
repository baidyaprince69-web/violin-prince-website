"""Tests for scheduled and manually requested Global Director batch dates."""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

from global_director_batch_date import resolve_production_date  # noqa: E402


class GlobalDirectorBatchDateTests(unittest.TestCase):
    def test_scheduled_run_targets_next_ist_calendar_day(self):
        now = datetime(2026, 12, 7, 22, 17, tzinfo=ZoneInfo("Asia/Kolkata"))
        self.assertEqual(
            resolve_production_date(event_name="schedule", now=now),
            "2026-12-08",
        )

    def test_manual_run_without_date_targets_today(self):
        now = datetime(2026, 12, 7, 22, 17, tzinfo=ZoneInfo("Asia/Kolkata"))
        self.assertEqual(
            resolve_production_date(event_name="workflow_dispatch", now=now),
            "2026-12-07",
        )

    def test_explicit_date_overrides_event_default(self):
        now = datetime(2026, 12, 7, 22, 17, tzinfo=ZoneInfo("Asia/Kolkata"))
        self.assertEqual(
            resolve_production_date(
                requested_date="2027-01-03",
                event_name="schedule",
                now=now,
            ),
            "2027-01-03",
        )

    def test_schedule_date_rolls_over_year_boundary(self):
        now = datetime(2026, 12, 31, 23, 59, tzinfo=ZoneInfo("Asia/Kolkata"))
        self.assertEqual(
            resolve_production_date(event_name="schedule", now=now),
            "2027-01-01",
        )

    def test_aware_datetime_is_converted_to_ist_before_date_selection(self):
        # 18:45 UTC is already 00:15 on the following date in India.
        now = datetime(2026, 12, 7, 18, 45, tzinfo=timezone.utc)
        self.assertEqual(
            resolve_production_date(event_name="workflow_dispatch", now=now),
            "2026-12-08",
        )

    def test_noncanonical_or_invalid_explicit_date_is_rejected(self):
        for value in ("07-12-2026", "2026-02-30", "2026-12-7"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
                    resolve_production_date(requested_date=value, now=datetime(2026, 12, 7, tzinfo=ZoneInfo("Asia/Kolkata")))


if __name__ == "__main__":
    unittest.main()
