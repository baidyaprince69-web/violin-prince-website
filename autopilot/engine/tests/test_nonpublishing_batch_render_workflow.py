"""Safety contract for the non-publishing educational batch renderer."""
from __future__ import annotations

import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "violin-prince-nonpublishing-batch-render.yml"


class NonPublishingBatchRenderWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")

    def test_workflow_is_manual_or_explicitly_triggered_not_scheduled(self):
        self.assertIn("workflow_dispatch:", self.text)
        self.assertIn('".autopilot/run-nonpublishing-render-trigger.json"', self.text)
        self.assertNotIn("  schedule:", self.text)

    def test_only_approved_educational_motion_graphics_slots_are_allowed(self):
        self.assertIn('allowed = {"music-secrets", "production-tech", "melody-stories"}', self.text)
        self.assertIn("if not set(slots).issubset(allowed):", self.text)
        self.assertIn("Real Performance is excluded.", self.text)
        self.assertIn("daily_readiness.py", self.text)

    def test_render_is_bound_to_the_exact_batch_snapshot(self):
        self.assertIn("load_daily_batch(batch_path, expected_date=production_date)", self.text)
        self.assertIn("EXPECTED_BATCH_SHA256", self.text)
        self.assertIn('sha256sum "$BATCH_PATH"', self.text)
        self.assertIn("run_daily_plan.py", self.text)
        self.assertIn("--workspace-root", self.text)

    def test_no_youtube_oauth_or_public_upload_action_is_present(self):
        for secret_or_variable in (
            "YOUTUBE_CLIENT_ID",
            "YOUTUBE_CLIENT_SECRET",
            "YOUTUBE_REFRESH_TOKEN",
            "YOUTUBE_EXPECTED_CHANNEL_ID",
            "publish_daily_short.py",
            "upload_public_short_uploadpost.py",
        ):
            self.assertNotIn(secret_or_variable, self.text)
        self.assertIn('PUBLISH_ENABLED: "false"', self.text)
        self.assertIn("PRIVATE_VOICE_REPO_TOKEN", self.text)
        self.assertIn("actions/upload-artifact@v4", self.text)
        self.assertIn("retention-days: 3", self.text)

    def test_matrix_is_serialized_to_protect_the_private_voice_worker(self):
        self.assertIn("max-parallel: 1", self.text)
        self.assertNotIn("Publish approved daily slot PUBLICLY", self.text)
        self.assertIn("Publishing: disabled", self.text)


if __name__ == "__main__":
    unittest.main()
