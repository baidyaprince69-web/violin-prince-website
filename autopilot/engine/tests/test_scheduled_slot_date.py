from __future__ import annotations

import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from scheduled_slot_date import resolve_scheduled_production_date

IST = ZoneInfo("Asia/Kolkata")

ONE_DAY_RELEASE_OVERRIDE = {
    "schema_version": 1,
    "overrides": {
        "2026-12-22": {
            "30 17 * * *": {
                "slot_id": "real-performance",
                "reason": "Defer the Melody Stories slot so Music Secrets is the first public release.",
            },
            "30 23 * * *": {
                "slot_id": "music-secrets",
                "reason": "Creator-selected first public release: Music Secrets at 23:30 IST on 2026-12-22.",
            },
        }
    },
}


class ScheduledSlotDateTests(unittest.TestCase):
    def test_early_0530_trigger_within_two_minute_grace_uses_current_batch_date(self):
        now = datetime(2026, 12, 4, 5, 29, 31, tzinfo=IST)
        result = resolve_scheduled_production_date("30 5 * * *", now=now)

        self.assertEqual(result["production_date"], "2026-12-04")
        self.assertEqual(result["scheduled_slot_ist"], "2026-12-04 05:30 IST")
        self.assertEqual(result["slot_id"], "music-secrets")
        self.assertEqual(result["delay_minutes"], 0)

    def test_trigger_more_than_two_minutes_early_resolves_previous_occurrence(self):
        now = datetime(2026, 12, 4, 5, 27, 59, tzinfo=IST)
        result = resolve_scheduled_production_date("30 5 * * *", now=now)

        self.assertEqual(result["production_date"], "2026-12-03")
        self.assertEqual(result["scheduled_slot_ist"], "2026-12-03 05:30 IST")
        self.assertEqual(result["slot_id"], "music-secrets")
        self.assertEqual(result["delay_minutes"], 1437)

    def test_late_2330_ist_trigger_after_midnight_keeps_previous_local_date(self):
        now = datetime(2026, 11, 22, 0, 12, tzinfo=IST)
        result = resolve_scheduled_production_date("30 23 * * *", now=now)

        self.assertEqual(result["production_date"], "2026-11-21")
        self.assertEqual(result["scheduled_slot_ist"], "2026-11-21 23:30 IST")
        self.assertEqual(result["delay_minutes"], 42)

    def test_late_daytime_trigger_keeps_its_local_date(self):
        now = datetime(2026, 11, 22, 17, 42, tzinfo=IST)
        result = resolve_scheduled_production_date("30 17 * * *", now=now)

        self.assertEqual(result["production_date"], "2026-11-22")
        self.assertEqual(result["scheduled_slot_ist"], "2026-11-22 17:30 IST")
        self.assertEqual(result["slot_id"], "production-tech")
        self.assertEqual(result["delay_minutes"], 12)

    def test_all_four_cron_expressions_map_to_the_new_release_order(self):
        cases = (
            ("30 5 * * *", datetime(2026, 11, 22, 5, 35, tzinfo=IST), "05:30", "music-secrets"),
            ("30 11 * * *", datetime(2026, 11, 22, 11, 35, tzinfo=IST), "11:30", "melody-stories"),
            ("30 17 * * *", datetime(2026, 11, 22, 17, 35, tzinfo=IST), "17:30", "production-tech"),
            ("30 23 * * *", datetime(2026, 11, 22, 23, 35, tzinfo=IST), "23:30", "real-performance"),
        )
        for cron, now, expected_time, expected_slot in cases:
            with self.subTest(cron=cron):
                result = resolve_scheduled_production_date(cron, now=now)
                self.assertEqual(result["production_date"], "2026-11-22")
                self.assertEqual(result["slot_id"], expected_slot)
                self.assertTrue(str(result["scheduled_slot_ist"]).endswith(expected_time + " IST"))

    def test_current_date_override_skips_melody_and_selects_music_for_2330(self):
        at_1730 = resolve_scheduled_production_date(
            "30 17 * * *",
            now=datetime(2026, 12, 22, 17, 35, tzinfo=IST),
            schedule_overrides=ONE_DAY_RELEASE_OVERRIDE,
        )
        at_2330 = resolve_scheduled_production_date(
            "30 23 * * *",
            now=datetime(2026, 12, 22, 23, 35, tzinfo=IST),
            schedule_overrides=ONE_DAY_RELEASE_OVERRIDE,
        )

        self.assertEqual(at_1730["slot_id"], "real-performance")
        self.assertEqual(at_2330["slot_id"], "music-secrets")
        self.assertTrue(at_1730["override_applied"])
        self.assertTrue(at_2330["override_applied"])
        self.assertIn("Music Secrets", at_2330["override_reason"])

    def test_overrides_do_not_leak_into_the_next_production_date(self):
        result = resolve_scheduled_production_date(
            "30 23 * * *",
            now=datetime(2026, 12, 23, 23, 35, tzinfo=IST),
            schedule_overrides=ONE_DAY_RELEASE_OVERRIDE,
        )
        self.assertEqual(result["slot_id"], "real-performance")
        self.assertFalse(result["override_applied"])

    def test_invalid_override_cron_fails_closed(self):
        invalid = {
            "schema_version": 1,
            "overrides": {
                "2026-12-22": {
                    "0 23 * * *": {
                        "slot_id": "music-secrets",
                        "reason": "Invalid cron must be rejected.",
                    }
                }
            },
        }
        with self.assertRaisesRegex(ValueError, "Unsupported override cron"):
            resolve_scheduled_production_date(
                "30 23 * * *",
                now=datetime(2026, 12, 22, 23, 35, tzinfo=IST),
                schedule_overrides=invalid,
            )

    def test_invalid_override_reason_fails_closed(self):
        invalid = {
            "schema_version": 1,
            "overrides": {
                "2026-12-22": {
                    "30 23 * * *": {"slot_id": "music-secrets", "reason": "  "},
                }
            },
        }
        with self.assertRaisesRegex(ValueError, "single-line reason"):
            resolve_scheduled_production_date(
                "30 23 * * *",
                now=datetime(2026, 12, 22, 23, 35, tzinfo=IST),
                schedule_overrides=invalid,
            )

    def test_run_438_minutes_late_keeps_0530_batch_date(self):
        now = datetime(2026, 11, 25, 12, 48, tzinfo=IST)
        result = resolve_scheduled_production_date("30 5 * * *", now=now)

        self.assertEqual(result["production_date"], "2026-11-25")
        self.assertEqual(result["scheduled_slot_ist"], "2026-11-25 05:30 IST")
        self.assertEqual(result["slot_id"], "music-secrets")
        self.assertEqual(result["delay_minutes"], 438)

    def test_run_493_minutes_late_keeps_previous_date_for_2330_batch(self):
        now = datetime(2026, 11, 25, 7, 43, tzinfo=IST)
        result = resolve_scheduled_production_date("30 23 * * *", now=now)

        self.assertEqual(result["production_date"], "2026-11-24")
        self.assertEqual(result["scheduled_slot_ist"], "2026-11-24 23:30 IST")
        self.assertEqual(result["slot_id"], "real-performance")
        self.assertEqual(result["delay_minutes"], 493)

    def test_six_hours_late_is_not_ambiguous_for_a_daily_unique_cron(self):
        now = datetime(2026, 11, 22, 11, 30, tzinfo=IST)
        result = resolve_scheduled_production_date("30 5 * * *", now=now)

        self.assertEqual(result["production_date"], "2026-11-22")
        self.assertEqual(result["delay_minutes"], 360)

    def test_unknown_schedule_expression_fails_closed(self):
        now = datetime(2026, 11, 22, 0, 12, tzinfo=IST)
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            resolve_scheduled_production_date("15 18 * * *", now=now)

    def test_naive_clock_value_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            resolve_scheduled_production_date(
                "30 23 * * *", now=datetime(2026, 11, 22, 0, 12)
            )


if __name__ == "__main__":
    unittest.main()
