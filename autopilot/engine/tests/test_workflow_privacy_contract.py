"""Privacy and direct-publication regression checks for the Autopilot workflow."""
from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from full_body_performance_rig import (
    _build_instrument_occlusion_report,
    _build_premium_character_quality_gate,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "violin-prince-autopilot.yml"
FULL_BODY_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "full-body-performance-rig.yml"


class WorkflowPublicationContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow_text = WORKFLOW.read_text(encoding="utf-8")
        cls.full_body_workflow_text = FULL_BODY_WORKFLOW.read_text(encoding="utf-8")


    def test_full_body_workflow_enforces_instrument_occlusion_quality_report(self):
        self.assertIn('report.get("instrument_occlusion", {})', self.full_body_workflow_text)
        self.assertIn('instrument.get("status") == "passed"', self.full_body_workflow_text)
        self.assertIn('instrument_metrics.get("static_bow_residual_pixels", -1) == 0', self.full_body_workflow_text)
        self.assertIn('instrument.get("visual_review_still_required") is True', self.full_body_workflow_text)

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

    def test_instrument_occlusion_report_checks_grip_order_and_duplicate_static_bow(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            canvas_width, canvas_height = 80, 60

            violin = Image.new("RGBA", (30, 12), (128, 58, 35, 0))
            ImageDraw.Draw(violin).rounded_rectangle(
                (1, 1, 28, 10), radius=3, fill=(128, 58, 35, 255)
            )
            violin.save(root / "violin.png")

            bow = Image.new("RGBA", (45, 40), (0, 0, 0, 0))
            ImageDraw.Draw(bow).line(
                (8, 35, 40, 2), fill=(70, 45, 27, 255), width=3
            )
            bow.save(root / "bow.png")

            hand = Image.new("RGBA", (15, 15), (184, 125, 90, 255))
            hand.save(root / "left-hand.png")

            bow_mask = np.zeros((canvas_height, canvas_width), dtype=np.uint8)
            bow_alpha = np.asarray(bow.getchannel("A"), dtype=np.uint8)
            bow_mask[10:50, 10:55] = bow_alpha
            violin_mask = np.zeros_like(bow_mask)
            violin_alpha = np.asarray(violin.getchannel("A"), dtype=np.uint8)
            violin_mask[20:32, 25:55] = violin_alpha

            source_alpha = np.full((canvas_height, canvas_width), 255, dtype=np.uint8)
            source_alpha[bow_mask > 12] = 0

            def save_canvas(name, alpha):
                rgba = np.zeros((canvas_height, canvas_width, 4), dtype=np.uint8)
                rgba[:, :, :3] = (35, 40, 48)
                rgba[:, :, 3] = alpha
                Image.fromarray(rgba, mode="RGBA").save(root / name)

            save_canvas("torso.png", source_alpha)
            save_canvas("base.png", source_alpha)
            save_canvas("head.png", np.zeros_like(source_alpha))
            save_canvas("face.png", np.zeros_like(source_alpha))

            character = {
                "canvas": {"width": canvas_width, "height": canvas_height},
                "props": {
                    "violin": {
                        "src": "violin.png", "x": 25, "y": 20,
                        "width": 30, "height": 12, "z_index": 25,
                        "attach_to": "torso",
                    },
                    "bow": {
                        "src": "bow.png", "x": 10, "y": 10,
                        "width": 45, "height": 40, "z_index": 35,
                        "attach_to": "left_hand",
                    },
                },
                "layers": [
                    {"role": "torso", "src": "torso.png", "x": 0, "y": 0, "z_index": 10},
                    {"role": "head", "src": "head.png", "x": 0, "y": 0, "z_index": 50},
                    {"role": "face", "src": "face.png", "x": 0, "y": 0, "z_index": 60},
                    {"role": "left_hand", "src": "left-hand.png", "x": 15, "y": 32, "z_index": 40},
                ],
                "base_art": {"src": "base.png", "x": 0, "y": 0},
            }
            prop_masks = {"bow": bow_mask, "violin": violin_mask}

            report = _build_instrument_occlusion_report(root, character, prop_masks)
            self.assertEqual(report["status"], "passed")
            self.assertTrue(all(report["checks"].values()))
            self.assertGreater(
                report["source_pixel_metrics"]["bowing_hand_bow_contact_pixels"], 0
            )
            self.assertGreater(
                report["source_pixel_metrics"]["bow_violin_intersection_pixels"], 0
            )
            self.assertEqual(report["source_pixel_metrics"]["static_bow_residual_pixels"], 0)
            self.assertTrue(report["visual_review_still_required"])

            duplicate_character = copy.deepcopy(character)
            duplicate_alpha = source_alpha.copy()
            bow_y, bow_x = np.argwhere(bow_mask > 12)[0]
            duplicate_alpha[bow_y, bow_x] = 255
            save_canvas("torso-with-duplicate-bow.png", duplicate_alpha)
            duplicate_character["layers"][0]["src"] = "torso-with-duplicate-bow.png"
            duplicate_report = _build_instrument_occlusion_report(
                root, duplicate_character, prop_masks
            )
            self.assertEqual(duplicate_report["status"], "blocked")
            self.assertFalse(duplicate_report["checks"]["mobile_bow_absent_from_static_art"])
            self.assertGreater(
                duplicate_report["source_pixel_metrics"]["static_bow_residual_pixels"], 0
            )

            wrong_order = copy.deepcopy(character)
            wrong_order["props"]["bow"]["z_index"] = 20
            order_report = _build_instrument_occlusion_report(root, wrong_order, prop_masks)
            self.assertEqual(order_report["status"], "blocked")
            self.assertFalse(order_report["checks"]["violin_bow_hand_z_order"])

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
        self.assertIn("queue: max", self.workflow_text)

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

    def test_scheduled_ready_slots_publish_publicly_through_native_youtube_api(self):
        self.assertIn("Select the pre-authored public-ready plan for this exact scheduled category", self.workflow_text)
        self.assertIn('--slot-id "$SCHEDULED_SLOT_ID"', self.workflow_text)
        self.assertIn("select_public_queue.py", self.workflow_text)
        self.assertNotIn("scheduled_story_builder.py", self.workflow_text)
        self.assertIn("group: violin-prince-public-youtube-queue", self.workflow_text)
        self.assertIn("select_public_queue.py", self.workflow_text)
        self.assertIn("Publish approved daily slot PUBLICLY to YouTube via native YouTube API", self.workflow_text)
        self.assertIn("publish_daily_short.py", self.workflow_text)
        self.assertIn("YOUTUBE_CLIENT_ID", self.workflow_text)
        self.assertIn("YOUTUBE_CLIENT_SECRET", self.workflow_text)
        self.assertIn("YOUTUBE_REFRESH_TOKEN", self.workflow_text)
        self.assertIn("youtube_channel_audit import scan_uploads_playlist", self.workflow_text)
        self.assertIn('YOUTUBE_PRIVACY_STATUS: "public"', self.workflow_text)
        self.assertNotIn("upload_public_short_uploadpost.py", self.workflow_text)
        self.assertNotIn("upload_private_preview_uploadpost.py", self.workflow_text)
        self.assertNotIn('YOUTUBE_PRIVACY_STATUS: "private"', self.workflow_text)
        self.assertIn("needs.daily_readiness.outputs.slot_status == 'ready'", self.workflow_text)


    def test_daily_global_director_batch_replaces_per_cron_copilot_research(self):
        self.assertIn("daily Global Director batch", self.workflow_text)
        self.assertIn("Select the pre-authored public-ready plan", self.workflow_text)
        self.assertIn("SCHEDULED_SLOT_ID", self.workflow_text)
        production_checkout = self.workflow_text.split(
            "Check out the daily Global Director batch", 1
        )[1].split("Read ChatGPT daily production request", 1)[0]
        self.assertIn("ref: ${{ github.sha }}", production_checkout)
        self.assertNotIn("ref: main", production_checkout)
        self.assertIn("Verify pinned production commit and selected batch snapshot", production_checkout)
        self.assertIn("sha256sum", production_checkout)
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

    def test_private_voice_api_access_is_checked_before_expensive_production(self):
        preflight = self.workflow_text.split("  fast_preflight:", 1)[1].split(
            "  daily_readiness:", 1
        )[0]
        self.assertIn("PRIVATE_VOICE_REPO_TOKEN", preflight)
        self.assertIn("private-qwen3-narration.yml", preflight)
        self.assertIn("invalid, expired or revoked", preflight)
        self.assertIn("Actions: read and write", preflight)
        self.assertIn("Contents: read", preflight)
        self.assertIn("needs: [daily_readiness, fast_preflight]", self.workflow_text)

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
        self.assertIn("publish_daily_short.py", self.workflow_text)
        self.assertNotIn("upload_public_short_uploadpost.py", self.workflow_text)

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

    def test_full_body_review_preview_runs_on_scoped_main_updates(self):
        workflow = self.full_body_workflow_text
        push = workflow.split("  push:", 1)[1].split("  pull_request:", 1)[0]
        self.assertIn("- main", push)
        self.assertIn("- feat/fullbody-violin-performance-rig", push)
        self.assertIn('"autopilot/engine/**"', push)
        self.assertIn('".github/workflows/full-body-performance-rig.yml"', push)

    def test_full_body_review_artifact_includes_creator_review_guide(self):
        workflow = self.full_body_workflow_text
        self.assertIn("--guide-output work/full-body-rig/CREATOR-REVIEW-GUIDE.md", workflow)
        self.assertIn("work/full-body-rig/CREATOR-REVIEW-GUIDE.md", workflow)
        self.assertIn("production-approval-template.json", workflow)

    def test_full_body_review_artifact_generates_its_hand_detail_evidence(self):
        workflow = self.full_body_workflow_text
        self.assertIn('crop=560:520:0:220,scale=448:416', workflow)
        self.assertIn("hands-review-contact-sheet.jpg", workflow)
        self.assertIn("work/full-body-rig/hand-detail-qa/hands-review-contact-sheet.jpg", workflow)

    def test_full_body_motion_qa_checks_attached_bow_transform_and_grip_fidelity(self):
        workflow = self.full_body_workflow_text
        self.assertIn(
            'presenter_bow_attached_transform_track_count") == 1',
            workflow,
        )
        self.assertIn('bow_attached_tip_travel_range_px", 0) >= 26', workflow)
        self.assertIn(
            'bow_grip_attachment_error_max_px", float("inf")) <= 1.0',
            workflow,
        )
        self.assertNotIn("presenter_bow_slide_track_count", workflow)
        self.assertNotIn("bow_slide_travel_range_px", workflow)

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
