from __future__ import annotations

import unittest
from pathlib import Path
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


class ManualSlotWorkflowContractTests(unittest.TestCase):
    def test_recovery_uses_the_same_ready_gate_renderer_and_public_uploader(self):
        workflow = (
            Path(__file__).resolve().parents[3]
            / ".github"
            / "workflows"
            / "violin-prince-autopilot.yml"
        ).read_text(encoding="utf-8")

        self.assertIn("manual_slot_context.py", workflow)
        self.assertIn("inputs.slot_id != 'none'", workflow)
        self.assertIn("SLOT_BATCH_MODE", workflow)
        self.assertIn("Run the selected ChatGPT-directed slot through Motion + HyperFrames", workflow)
        self.assertIn("needs.daily_readiness.outputs.slot_status == 'ready'", workflow)
        self.assertIn("publish_daily_short.py", workflow)
        self.assertIn("via native YouTube API", workflow)
        self.assertIn("YOUTUBE_CLIENT_ID", workflow)
        self.assertIn("YOUTUBE_CLIENT_SECRET", workflow)
        self.assertIn("YOUTUBE_REFRESH_TOKEN", workflow)
        self.assertIn('YOUTUBE_PRIVACY_STATUS: "public"', workflow)
        self.assertIn('PUBLISH_ENABLED: "false"', workflow)


if __name__ == "__main__":
    unittest.main()
