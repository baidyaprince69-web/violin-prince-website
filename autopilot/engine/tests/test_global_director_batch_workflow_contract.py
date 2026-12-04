"""Safety contract for the autonomous Global Director batch-preparation workflow."""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DAILY_BATCH = ROOT / ".github" / "workflows" / "global-director-daily-batch.yml"
PRODUCTION = ROOT / ".github" / "workflows" / "violin-prince-autopilot.yml"


class GlobalDirectorBatchWorkflowContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daily = DAILY_BATCH.read_text(encoding="utf-8")
        cls.production = PRODUCTION.read_text(encoding="utf-8")

    def test_daily_generator_runs_before_first_ist_production_slot(self):
        self.assertIn('cron: "0 2 * * *"', self.daily)
        self.assertIn('timezone: "Asia/Kolkata"', self.daily)
        self.assertIn("global_director_batch_builder.py", self.daily)
        self.assertIn("PRODUCTION_DATE", self.daily)

    def test_daily_generator_uses_free_keyless_provider_and_not_copilot(self):
        self.assertIn("VIOLIN_TEXT_PLANNER_PROVIDER: freellmapi", self.daily)
        self.assertIn("freellmapi/bootstrap.mjs", self.daily)
        self.assertIn("freellmapi/get-gateway-key.mjs", self.daily)
        self.assertIn("global_director_batch_builder.py", self.daily)
        self.assertNotIn("COPILOT_GITHUB_TOKEN", self.daily)
        self.assertNotIn("@github/copilot", self.daily)

    def test_gateway_is_loopback_only_and_secrets_are_cleaned(self):
        self.assertIn("--publish 127.0.0.1:3001:3001", self.daily)
        self.assertIn("docker rm -f freellmapi-vp-daily-batch", self.daily)
        self.assertIn("rm -f", self.daily)
        self.assertIn("freellmapi-api-key.txt", self.daily)
        self.assertIn("contents: write", self.daily)

    def test_daily_generator_cannot_publish_videos_or_call_existing_producer(self):
        self.assertIn('PUBLISH_ENABLED: "false"', self.daily)
        self.assertNotIn("UPLOAD_POST_API_KEY", self.daily)
        self.assertNotIn("upload_public_short_uploadpost.py", self.daily)
        self.assertNotIn("run_daily_plan.py", self.daily)
        self.assertNotIn("workflow_run:", self.daily)
        self.assertIn("permissions:\n  contents: write", self.daily)

    def test_existing_six_hour_production_schedule_is_left_separate(self):
        self.assertIn('cron: "30 5 * * *"', self.production)
        self.assertIn('cron: "30 11 * * *"', self.production)
        self.assertIn('cron: "30 17 * * *"', self.production)
        self.assertIn('cron: "30 23 * * *"', self.production)
        self.assertIn("select_public_queue.py", self.production)
        self.assertIn("Publish approved daily slot PUBLICLY to YouTube via Upload-Post", self.production)
        self.assertNotIn("global_director_batch_builder.py", self.production)


if __name__ == "__main__":
    unittest.main()
