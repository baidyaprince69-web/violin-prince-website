"""Static contract tests for the manual-only FreeLLMAPI Director preview workflow."""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github" / "workflows" / "master-creative-director-freellmapi.yml"


class FreeLLMApiDirectorWorkflowContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = WORKFLOW.read_text(encoding="utf-8")

    def test_workflow_is_manual_only_and_read_only(self):
        self.assertIn("workflow_dispatch:", self.source)
        self.assertNotIn("schedule:", self.source)
        self.assertIn("permissions:\n  contents: read", self.source)
        self.assertIn('AUTOPILOT_ENABLED: "false"', self.source)
        self.assertIn('PUBLISH_ENABLED: "false"', self.source)

    def test_batch_input_is_confined_to_the_source_verified_daily_batch_directory(self):
        self.assertIn("Validate selected batch path is inside the daily-batches directory", self.source)
        self.assertIn('root / ".autopilot" / "daily-batches"', self.source)
        self.assertIn("requested.is_absolute()", self.source)
        self.assertIn('".." in requested.parts', self.source)
        self.assertIn("(root / requested).resolve(strict=True)", self.source)

    def test_no_publishing_credentials_or_uploader_are_configured(self):
        for forbidden in (
            "UPLOAD_POST_API_KEY",
            "YOUTUBE_ACCESS_TOKEN",
            "YOUTUBE_CLIENT_SECRET",
            "upload_to_youtube",
            "youtube_uploader",
            "publish_to_youtube: true",
        ):
            self.assertNotIn(forbidden, self.source)
        self.assertNotIn("${{ secrets.", self.source)

    def test_ephemeral_gateway_and_credentials_are_removed_and_only_preview_artifacts_are_uploaded(self):
        self.assertIn("freellmapi/bootstrap.mjs", self.source)
        self.assertIn("freellmapi/get-gateway-key.mjs", self.source)
        self.assertIn("freellmapi-config.json", self.source)
        self.assertIn("freellmapi-runtime.json", self.source)
        self.assertIn("freellmapi-api-key.txt", self.source)
        self.assertIn("if: always()", self.source)
        self.assertIn("docker rm -f freellmapi-vp-director", self.source)
        self.assertIn("actions/upload-artifact@v4", self.source)
        self.assertIn("retention-days: 14", self.source)
        self.assertIn("not production approval", self.source)


if __name__ == "__main__":
    unittest.main()
