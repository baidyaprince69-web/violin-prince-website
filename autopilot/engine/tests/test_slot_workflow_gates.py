from __future__ import annotations
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github" / "workflows" / "violin-prince-autopilot.yml"


def top_level_job_block(content: str, job_name: str) -> str:
    lines = content.splitlines()
    heading = f"  {job_name}:"
    try:
        start = lines.index(heading) + 1
    except ValueError as exc:
        raise AssertionError(f"Could not locate top-level job {job_name!r}.") from exc
    end = next(
        (
            index for index in range(start, len(lines))
            if lines[index].startswith("  ")
            and not lines[index].startswith("    ")
            and lines[index].strip().endswith(":")
        ),
        len(lines),
    )
    return "\n".join(lines[start:end])


class BlockedSlotWorkflowTests(unittest.TestCase):
    def test_blocked_slot_never_enters_production_job(self):
        content = WORKFLOW.read_text(encoding="utf-8")
        produce = top_level_job_block(content, "produce")
        self.assertIn("needs.daily_readiness.outputs.slot_status == 'ready'", produce)

    def test_blocked_slot_has_a_summary_and_no_publication_attempt(self):
        content = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("  report_blocked_slot:", content)
        self.assertIn("No narration, MP4 render or YouTube upload was attempted.", content)
        self.assertIn("  report_readiness_blocked:", content)

    def test_readiness_blockers_are_forwarded_to_the_scheduled_job_summary(self):
        content = WORKFLOW.read_text(encoding="utf-8")
        readiness = top_level_job_block(content, "daily_readiness")
        report = top_level_job_block(content, "report_readiness_blocked")
        self.assertIn("blockers_json: ${{ steps.readiness.outputs.blockers_json }}", readiness)
        self.assertIn("BLOCKERS_JSON: ${{ needs.daily_readiness.outputs.blockers_json }}", report)
        self.assertIn("blockers = json.loads(raw)", report)
        self.assertIn("Exact production blockers", report)
        self.assertNotIn("A required voice, illustration or production approval gate did not pass.", report)

    def test_separate_run_now_workflow_uses_the_public_queue(self):
        run_now = ROOT / ".github" / "workflows" / "violin-prince-run-now.yml"
        content = run_now.read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", content)
        self.assertIn("group: violin-prince-public-youtube-queue", content)
        self.assertIn("select_public_queue.py", content)
        self.assertIn("daily_readiness.py", content)
        self.assertIn('SLOT_ID: ${{ steps.batch.outputs.slot_id }}', content)
        self.assertIn('--slot-id "$SLOT_ID"', content)
        self.assertIn("run_daily_plan.py", content)
        self.assertIn("publish_daily_short.py", content)
        self.assertIn("via native YouTube API", content)
        self.assertIn("YOUTUBE_CLIENT_ID", content)
        self.assertIn("YOUTUBE_CLIENT_SECRET", content)
        self.assertIn("YOUTUBE_REFRESH_TOKEN", content)
        self.assertIn('YOUTUBE_PRIVACY_STATUS: "public"', content)
        self.assertIn('_require_public_creator_approval()', content)
        self.assertIn('_require_slot_animation_approval(os.environ["SLOT_ID"])', content)
        self.assertNotIn("upload_public_short_uploadpost.py", content)
        self.assertIn('PUBLISH_ENABLED: "false"', content)
        self.assertNotIn("upload_private_preview_uploadpost.py", content)

    def test_ready_scheduled_slot_uploads_a_public_youtube_video(self):
        content = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("select_public_queue.py", content)
        self.assertIn("Select the pre-authored public-ready plan for this exact scheduled category", content)
        self.assertIn("select_public_queue.py", content)
        self.assertNotIn("scheduled_story_builder.py", content)
        self.assertNotIn("COPILOT_GITHUB_TOKEN", content)
        self.assertNotIn("@github/copilot", content)
        self.assertIn('--slot-id "$SCHEDULED_SLOT_ID"', content)
        self.assertIn("group: violin-prince-public-youtube-queue", content)
        self.assertIn("production_date: ${{ steps.batch.outputs.production_date }}", content)
        self.assertIn("- name: Publish approved daily slot PUBLICLY to YouTube via native YouTube API", content)
        self.assertIn("python autopilot/engine/publish_daily_short.py", content)
        self.assertNotIn("upload_public_short_uploadpost.py", content)
        self.assertIn('YOUTUBE_PRIVACY_STATUS: "public"', content)
        self.assertIn('PUBLISH_ENABLED: "false"', content)
        self.assertIn("needs.daily_readiness.outputs.slot_status == 'ready'", content)
        self.assertIn("Retain scheduled YouTube upload artifact for recovery", content)
        self.assertIn("creative_plan.json", content)
        self.assertNotIn("python autopilot/engine/upload_private_preview_uploadpost.py", content)
        self.assertNotIn('YOUTUBE_PRIVACY_STATUS: "private"', content)


if __name__ == "__main__":
    unittest.main()
