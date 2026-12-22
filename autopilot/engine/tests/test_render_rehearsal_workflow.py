"""Safety contract for the non-publishing production render rehearsal."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github" / "workflows" / "violin-prince-render-rehearsal.yml"


class RenderRehearsalWorkflowContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.content = WORKFLOW.read_text(encoding="utf-8")

    def test_rehearsal_uses_the_exact_batch_renderer_and_slot_workspace(self):
        self.assertIn('run_daily_plan.py \\', self.content)
        self.assertIn('--batch "$SLOT_BATCH_PATH"', self.content)
        self.assertIn('--slot-id "$SLOT_ID"', self.content)
        self.assertIn('--workspace-root "$SLOT_WORKSPACE_ROOT"', self.content)
        self.assertIn("EXPECTED_BATCH_SHA256:", self.content)
        self.assertIn("load_daily_batch", self.content)
        self.assertIn("evaluate_daily_batch_readiness", self.content)

    def test_each_queued_request_uses_its_own_triggering_commit(self):
        self.assertEqual(self.content.count("ref: ${{ github.sha }}"), 2)
        self.assertNotIn("ref: main", self.content)

    def test_rehearsal_is_not_connected_to_any_public_upload_path(self):
        self.assertIn('PUBLISH_ENABLED: "false"', self.content)
        self.assertIn('public_uploader_invoked": False', self.content)
        self.assertIn('request.get("publish_to_youtube") is not False', self.content)
        self.assertIn('request.get("video_platform_uploads") is not False', self.content)
        self.assertNotIn("upload_public_short_uploadpost.py", self.content)
        self.assertNotIn("UPLOAD_POST_API_KEY", self.content)
        self.assertNotIn("YOUTUBE_EXPECTED_CHANNEL_ID", self.content)
        self.assertNotIn("Upload-Post", self.content)
        self.assertNotIn("privacy_status: \"private\"", self.content)

    def test_rehearsal_only_accepts_ready_educational_slots(self):
        self.assertIn('{"music-secrets", "production-tech", "melody-stories"}', self.content)
        self.assertIn('slot_status', self.content)
        self.assertIn('if str(selected.get("slot_status") or "ready").strip().lower() != "ready":', self.content)
        self.assertIn("Real Performance is not eligible", self.content)

    def test_rehearsal_is_serialized_with_public_production(self):
        self.assertIn("group: violin-prince-public-youtube-queue", self.content)
        self.assertIn("cancel-in-progress: false", self.content)
        self.assertIn("queue: max", self.content)

    def test_rehearsal_retains_mp4_and_independent_qa_evidence(self):
        self.assertIn("actions/upload-artifact@v4", self.content)
        self.assertIn("render-rehearsal-qa.json", self.content)
        self.assertIn("master-director-render-report.json", self.content)
        self.assertIn("publish_daily_short import validate_daily_bundle", self.content)


if __name__ == "__main__":
    unittest.main()
