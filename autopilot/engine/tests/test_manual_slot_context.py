from __future__ import annotations

import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from manual_slot_context import resolve_manual_slot_context

IST = ZoneInfo("Asia/Kolkata")


class ManualSlotContextTests(unittest.TestCase):
    def test_accepts_canonical_slot_for_today_in_ist(self):
        now = datetime(2026, 12, 15, 12, 30, tzinfo=IST)
        result = resolve_manual_slot_context("2026-12-15", "music-secrets", now=now)

        self.assertEqual(result["production_date"], "2026-12-15")
        self.assertEqual(result["slot_id"], "music-secrets")
        self.assertEqual(result["timezone"], "Asia/Kolkata")

    def test_rejects_a_past_batch_date(self):
        now = datetime(2026, 12, 15, 12, 30, tzinfo=IST)
        with self.assertRaisesRegex(ValueError, "today's Asia/Kolkata batch"):
            resolve_manual_slot_context("2026-12-14", "music-secrets", now=now)

    def test_rejects_a_future_batch_date(self):
        now = datetime(2026, 12, 15, 12, 30, tzinfo=IST)
        with self.assertRaisesRegex(ValueError, "today's Asia/Kolkata batch"):
            resolve_manual_slot_context("2026-12-16", "music-secrets", now=now)

    def test_rejects_unknown_slot(self):
        now = datetime(2026, 12, 15, 12, 30, tzinfo=IST)
        with self.assertRaisesRegex(ValueError, "canonical Autopilot slot"):
            resolve_manual_slot_context("2026-12-15", "unknown", now=now)

    def test_rejects_noncanonical_date_format(self):
        now = datetime(2026, 12, 15, 12, 30, tzinfo=IST)
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
            resolve_manual_slot_context("2026-12-15T12:30", "music-secrets", now=now)

    def test_rejects_naive_clock_value(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            resolve_manual_slot_context(
                "2026-12-15", "music-secrets", now=datetime(2026, 12, 15, 12, 30)
            )


if __name__ == "__main__":
    unittest.main()
