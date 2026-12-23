"""Static side-effect and privacy contract for the isolated daily batch workflow."""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github" / "workflows" / "global-director-daily-batch.yml"
PUBLISH_WORKFLOW = ROOT / ".github" / "workflows" / "violin-prince-autopilot.yml"


class GlobalDirectorWorkflowContractTests(unittest.TestCase):
    def test_batch_generator_is_scheduled_the_evening_before_and_targets_next_day(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn('cron: "15 23 * * *"', workflow)
        self.assertIn('timezone: "Asia/Kolkata"', workflow)
        self.assertIn("EVENT_NAME: ${{ github.event_name }}", workflow)
        self.assertIn(
            "from global_director_batch_date import resolve_production_date",
            workflow,
        )
        self.assertIn('event_name=event_name', workflow)
        self.assertIn('if event_name == "push":', workflow)
        self.assertIn("resolve_push_trigger_date", workflow)
        self.assertIn(".autopilot/run-global-director-trigger.json", workflow)
        self.assertIn("PYTHONPATH: autopilot/engine", workflow)
        self.assertIn("global_director_batch.py", workflow)

    def test_batch_workflow_has_no_copilot_dependency_or_publishing_commands(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertNotIn("COPILOT_GITHUB_TOKEN", workflow)
        self.assertNotIn("copilot setup", workflow.casefold())
        self.assertNotIn("publish_daily_short.py", workflow)
        self.assertNotIn("upload_public_short_uploadpost.py", workflow)
        self.assertNotIn("PUBLISH_ENABLED: \"true\"", workflow)
        self.assertIn("AUTOPILOT_TEXT_PROVIDER: freellmapi", workflow)
        self.assertIn("MASTER_DIRECTOR_PROVIDER: freellmapi", workflow)

    def test_creator_audio_is_only_resolved_from_runner_temp_not_public_assets(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn(
            "VIOLIN_RECORDING_PATH: ${{ runner.temp }}/violin-prince-private-audio/violin-performance.wav",
            workflow,
        )
        self.assertIn(
            'rm -f "${RUNNER_TEMP}/violin-prince-private-audio/violin-performance.wav"',
            workflow,
        )
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("/autopilot/engine/assets/violin-performance.wav", ignore)
        self.assertNotIn("autopilot/engine/assets/violin-performance.wav", workflow)

    def test_existing_publishing_workflow_remains_a_separate_file(self):
        self.assertTrue(PUBLISH_WORKFLOW.is_file())
        publishing = PUBLISH_WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("violin-prince-public-youtube-queue", publishing)
        self.assertIn("select_public_queue.py", publishing)
        self.assertIn("via native YouTube API", publishing)
        self.assertIn("publish_daily_short.py", publishing)
        self.assertIn("YOUTUBE_CLIENT_ID", publishing)
        self.assertIn("YOUTUBE_CLIENT_SECRET", publishing)
        self.assertIn("YOUTUBE_REFRESH_TOKEN", publishing)
        self.assertNotIn("upload_public_short_uploadpost.py", publishing)


if __name__ == "__main__":
    unittest.main()
