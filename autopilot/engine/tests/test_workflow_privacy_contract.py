"""Privacy and direct-publication regression checks for the Autopilot workflow."""
from __future__ import annotations

import unittest
from pathlib import Path

from full_body_performance_rig import _build_premium_character_quality_gate

REPO_ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "violin-prince-autopilot.yml"
FULL_BODY_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "full-body-performance-rig.yml"


class WorkflowPublicationContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow_text = WORKFLOW.read_text(encoding="utf-8")
        cls.full_body_workflow_text = FULL_BODY_WORKFLOW.read_text(encoding="utf-8")


    def test_full_body_quality_gate_describes_actual_rigid_sprite_release_state(self):
        report = _build_premium_character_quality_gate(
            composite_base={
                "underpaint_quality": "source_aligned_static_remainder_transparent_moving_head_bow_cutouts",
                "inpaint": "none_alpha_cutout_only",
                "source_alpha_preserved": True,
            },
            continuous_body_deformation={
                "method": "hierarchical_rigid_source_sprite_articulation",
                "deformable_roles": [],
                "deformable_layer_count": 0,
            },
            approved_joint_count=6,
            arm_bridge_count=4,
            joint_surface_count=10,
            finger_digit_count=4,
            finger_segment_count=12,
        )

        self.assertEqual(report["status"], "blocked_pending_visual_character_qa")
        self.assertEqual(report["inpaint_method"], "none_alpha_cutout_only")
        self.assertEqual(report["underpaint_policy"],
            "source_alpha_preserving_cutout_only_no_generated_inpaint")
        self.assertTrue(report["source_alpha_preserved"])
        self.assertIn("0 deformable mesh roles", report["body"])
        self.assertIn("blended rigid source-sprite transforms", report["joint_surfaces"])
        self.assertTrue(any("no re-tracing or re-approval" in item
                            for item in report["release_blockers"]))
        self.assertTrue(any("bow-stick and bow-hair alignment" in item
                            for item in report["release_blockers"]))
        self.assertTrue(all("mesh deformation" not in item
                            for item in report["release_blockers"]))

    def test_four_ist_cron_slots_are_declared_once(self):
        expected = [
            '    - cron: "30 5 * * *"',
            '    - cron: "30 11 * * *"',
            '    - cron: "30 17 * * *"',
            '    - cron: "30 23 * * *"',
        ]
        schedule = self.workflow_text.split("  schedule:\n", 1)[1].split(
            "  workflow_dispatch:", 1
        )[0]
        self.assertEqual(
            [line for line in schedule.splitlines() if "- cron:" in line],
            expected,
        )
        self.assertEqual(schedule.count('timezone: "Asia/Kolkata"'), 4)
        self.assertIn("cancel-in-progress: false", self.workflow_text)

    def test_daily_readiness_exposes_ready_output_once(self):
        job = self.workflow_text.split("  daily_readiness:\n", 1)[1].split(
            "\n  report_blocked_slot:", 1
        )[0]
        outputs = job.split("    steps:\n", 1)[0]
        ready_outputs = [
            line for line in outputs.splitlines()
            if line.startswith("      ready:")
        ]
        self.assertEqual(len(ready_outputs), 1, outputs)

    def test_scheduled_youtube_upload_artifact_is_retained_for_recovery(self):
        self.assertIn("actions/upload-artifact@v4", self.workflow_text)
        self.assertIn("Retain scheduled YouTube upload artifact for recovery", self.workflow_text)
        self.assertIn("retention-days: 3", self.workflow_text)
        self.assertNotIn("actions/download-artifact", self.workflow_text)
        self.assertNotIn("Upload finished video", self.workflow_text)
        self.assertNotIn("Preserve stage diagnostics", self.workflow_text)

    def test_scheduled_ready_slots_publish_publicly_through_upload_post(self):
        self.assertIn("Select the pre-authored public-ready plan for this exact scheduled category", self.workflow_text)
        self.assertIn('--slot-id "$SCHEDULED_SLOT_ID"', self.workflow_text)
        self.assertIn("select_public_queue.py", self.workflow_text)
        self.assertNotIn("scheduled_story_builder.py", self.workflow_text)
        self.assertIn("group: violin-prince-public-youtube-queue", self.workflow_text)
        self.assertIn("select_public_queue.py", self.workflow_text)
        self.assertIn("Publish approved daily slot PUBLICLY to YouTube via Upload-Post", self.workflow_text)
        self.assertIn("upload_public_short_uploadpost.py", self.workflow_text)
        self.assertNotIn("upload_private_preview_uploadpost.py", self.workflow_text)
        self.assertIn('YOUTUBE_PRIVACY_STATUS: "public"', self.workflow_text)
        self.assertNotIn("publish_daily_short.py", self.workflow_text)
        self.assertNotIn('YOUTUBE_PRIVACY_STATUS: "private"', self.workflow_text)
        self.assertIn("needs.daily_readiness.outputs.slot_status == 'ready'", self.workflow_text)


    def test_daily_global_director_batch_replaces_per_cron_copilot_research(self):
        self.assertIn("daily Global Director batch", self.workflow_text)
        self.assertIn("Select the pre-authored public-ready plan", self.workflow_text)
        self.assertIn("SCHEDULED_SLOT_ID", self.workflow_text)
        self.assertIn("ref: main", self.workflow_text)
        self.assertNotIn("COPILOT_GITHUB_TOKEN", self.workflow_text)
        self.assertNotIn("@github/copilot", self.workflow_text)
        self.assertNotIn("scheduled_story_builder.py", self.workflow_text)

    def test_scheduled_handoff_is_not_named_as_a_private_preview(self):
        self.assertNotIn("violin-prince-private-preview-", self.workflow_text)
        self.assertIn("violin-prince-production-handoff-", self.workflow_text)
    def test_one_off_push_requests_cannot_bypass_the_scheduled_public_upload_guard(self):
        self.assertIn("Direct public publishing from this one-off handoff route is disabled", self.workflow_text)
        self.assertIn("The approved scheduled four-slot route handles public YouTube uploads", self.workflow_text)
        self.assertIn("publish_to_youtube=false", self.workflow_text)

    def test_private_voice_bridge_is_separate_from_video_delivery(self):
        self.assertIn("PRIVATE_VOICE_REPO_TOKEN", self.workflow_text)
        self.assertIn("Run the selected ChatGPT-directed slot through Motion + HyperFrames", self.workflow_text)
        self.assertNotIn("PRIVATE_REPO: baidyaprince69-web/violin-prince-private-voice", self.workflow_text)

    def test_expensive_production_requires_fast_preflight(self):
        self.assertIn("fast_preflight:", self.workflow_text)
        self.assertIn("needs: [daily_readiness, fast_preflight]", self.workflow_text)
        self.assertIn("needs.fast_preflight.result == 'success'", self.workflow_text)
        self.assertIn("ruff check --select F821,F822,F823 autopilot/engine", self.workflow_text)
        self.assertIn("test_hyperframes_pipeline.py", self.workflow_text)

    def test_public_youtube_upload_uses_dedicated_guarded_route(self):
        self.assertIn("github.event_name == 'schedule'", self.workflow_text)
        self.assertNotIn('PUBLISH_ENABLED: "true"', self.workflow_text)
        self.assertIn("upload_public_short_uploadpost.py", self.workflow_text)
        self.assertNotIn("publish_daily_short.py", self.workflow_text)

    def test_no_generic_publication_flag_is_enabled_during_rendering(self):
        self.assertIn('PUBLISH_ENABLED: "false"', self.workflow_text)
        self.assertNotIn('PUBLISH_DESTINATIONS: "youtube,instagram,facebook"', self.workflow_text)

    def test_stage_recovery_inputs_cannot_request_public_intermediate_artifacts(self):
        self.assertNotIn("inputs.source_run_id", self.workflow_text)
        self.assertNotIn("inputs.visual_feedback", self.workflow_text)
        self.assertNotIn("source_run_id:", self.workflow_text)
        self.assertNotIn("visual_feedback:", self.workflow_text)

    def test_full_body_extended_preview_requires_explicit_manual_visual_review(self):
        workflow = self.full_body_workflow_text
        dispatch = workflow.split("  workflow_dispatch:", 1)[1].split(
            "permissions:", 1
        )[0]
        self.assertIn("visual_review_approved:", dispatch)
        self.assertIn("type: boolean", dispatch)
        self.assertIn("required: false", dispatch)
        self.assertIn("default: false", dispatch)
        self.assertIn("watching a previous full-body-character-only-review", dispatch)
        self.assertIn("This does not", dispatch)
        self.assertIn(
            "MASTER_DIRECTOR_VISUAL_REVIEW_APPROVED: ${{ github.event_name == "
            "'workflow_dispatch' && inputs.visual_review_approved && 'true' || 'false' }}",
            workflow,
        )
        self.assertEqual(
            workflow.count("env.MASTER_DIRECTOR_VISUAL_REVIEW_APPROVED == 'true'"),
            9,
        )

    def test_full_body_joint_summary_distinguishes_approved_patches_from_residual_overlap_diagnostics(self):
        workflow = self.full_body_workflow_text
        self.assertIn(
            "Summarise activated lower-body joint artwork and remaining visual checks",
            workflow,
        )
        self.assertIn("six_user_approved_source_polygons_activated", workflow)
        self.assertIn("source_sha256_verified", workflow)
        self.assertIn("joint_region_hashes_verified", workflow)
        self.assertIn("artist_source_polygon_patch_created", workflow)
        self.assertIn("post-extraction diagnostic candidates", workflow)
        self.assertIn("not a request to redraw the six approved joint polygons", workflow)
        self.assertIn("premium_character_quality_gate", workflow)
        self.assertIn("JOINT-REVIEW-SUMMARY.md", workflow)
        self.assertIn("GITHUB_STEP_SUMMARY", workflow)
        self.assertIn("These polygons were explicitly approved previously", workflow)

    def test_full_body_preview_review_gate_never_enables_publishing_or_autopilot(self):
        workflow = self.full_body_workflow_text
        self.assertIn('PUBLISH_ENABLED: "false"', workflow)
        self.assertIn('AUTOPILOT_ENABLED: "false"', workflow)
        self.assertNotIn('PUBLISH_ENABLED: "true"', workflow)
        self.assertNotIn('AUTOPILOT_ENABLED: "true"', workflow)
        self.assertIn("Upload character-only rig review evidence", workflow)
        self.assertIn("Upload preview and QA evidence only", workflow)


if __name__ == "__main__":
    unittest.main()
