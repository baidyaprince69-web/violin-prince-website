from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from animation_production_gate import (
    AnimationProductionGateError,
    animation_production_blockers,
    require_approved_animation_production,
)


def valid_approval() -> dict:
    return {
        "schema_version": 1,
        "status": "approved",
        "mode": "animation_only",
        "provider": "test_video_provider",
        "renderer": "master_director_video",
        "static_image_fallback_allowed": False,
        "test_evidence": {
            "workflow_run_id": 123456,
            "workflow_status": "success",
            "preview_only": False,
            "test_only_audio": False,
            "approved_narration_present": True,
            "production_ready": True,
            "evidence_scope": "complete_production_sample",
            "director_shot_count": 8,
            "generated_video_asset_count": 8,
            "downloaded_video_asset_count": 8,
            "all_shots_have_video_assets": True,
            "actual_motion_verified": True,
            "static_image_only_shot_count": 0,
            "motion_coverage": 0.85,
            "final_video_verified": True,
        },
        "creator_review": {"approved": True},
    }


def _write_approved_presenter_rig(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "torso.png").write_bytes(b"creator-reviewed-rig-asset")
    (root / "character.json").write_text(
        json.dumps({"id": "violin-prince"}), encoding="utf-8"
    )
    (root / "separation-report.json").write_text(json.dumps({
        "character_id": "violin-prince",
        "status": "approved_for_production",
        "needs_visual_review": False,
    }), encoding="utf-8")
    from procedural_daily_renderer import rig_bundle_sha256

    (root / "production-approval.json").write_text(json.dumps({
        "schema_version": 1,
        "status": "approved",
        "creator_approved": True,
        "bundle_sha256": rig_bundle_sha256(root),
        "approved_slots": ["music-secrets", "production-tech", "melody-stories"],
        "review": {
            "source_artwork_preserved": True,
            "face_and_head_alignment_reviewed": True,
            "arm_joint_alignment_reviewed": True,
            "hand_articulation_reviewed": True,
            "occlusion_reviewed": True,
            "motion_preview_reviewed": True,
        },
    }), encoding="utf-8")
    return root


def valid_public_illustration_approval() -> dict:
    return {
        "schema_version": 1,
        "status": "approved_for_publication",
        "provider": "local_vector",
        "scope": "public_youtube",
        "renderer_version": "violin-prince-vector-illustrator-v1",
        "publishing_enabled": True,
        "test_evidence": {
            "workflow_run_id": 987654,
            "workflow_status": "success",
            "all_six_modes_passed": True,
            "story_profile_scenes_passed": True,
            "network_calls": False,
            "output_width": 1024,
            "output_height": 1792,
            "output_format": "JPEG",
            "modes": [
                "comparison", "cover_performance", "macro_illustration",
                "mechanism_illustration", "melody_map", "waveform",
            ],
        },
        "visual_review": {
            "status": "tested_style_approved_for_public_use_by_creator",
        },
        "creator_publication_approval": {
            "approved": True,
            "platform": "youtube",
            "privacy_status": "public",
            "no_private_preview_required": True,
            "approval_statement": "Creator authorizes public use of the reviewed vector illustration style.",
        },
    }


def valid_graphics_only_capability_approval() -> dict:
    approval = valid_approval()
    approval["production_pipeline"] = "procedural_2d"
    evidence = approval["test_evidence"]
    for field in (
        "generated_video_asset_count",
        "downloaded_video_asset_count",
        "all_shots_have_video_assets",
    ):
        evidence.pop(field, None)
    evidence.update({
        "preview_only": True,
        "test_only_audio": True,
        "approved_narration_present": False,
        "production_ready": False,
        "evidence_scope": "animation_renderer_and_motion_verification_only",
        "render_mode": "procedural_2d",
        "rendered_shot_count": 8,
        "animated_stagecraft_scene_count": 8,
        "animated_stagecraft_object_count": 24,
        "animated_presenter_count": 0,
        "rendered_layer_count": 0,
        "music_sync_cue_count": 3,
        "music_sync_event_count": 3,
        "measured_audio_sync_verified": True,
    })
    approval.pop("creator_review", None)
    return approval


class AnimationProductionGateTests(unittest.TestCase):
    def test_graphics_only_uses_renderer_capability_plus_public_style_approval(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            animation_path = root / "animation-production-approval.json"
            illustration_path = root / "illustration-approval.json"
            animation_path.write_text(
                json.dumps(valid_graphics_only_capability_approval()),
                encoding="utf-8",
            )
            illustration_path.write_text(
                json.dumps(valid_public_illustration_approval()),
                encoding="utf-8",
            )
            blockers = animation_production_blockers(
                animation_path,
                presentation_mode="motion_graphics_only",
                illustration_approval_file=illustration_path,
            )
        self.assertEqual(blockers, [])

    def test_graphics_only_rejects_vector_style_without_public_creator_approval(self):
        illustration = valid_public_illustration_approval()
        illustration["creator_publication_approval"]["no_private_preview_required"] = False
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            animation_path = root / "animation-production-approval.json"
            illustration_path = root / "illustration-approval.json"
            animation_path.write_text(
                json.dumps(valid_graphics_only_capability_approval()),
                encoding="utf-8",
            )
            illustration_path.write_text(json.dumps(illustration), encoding="utf-8")
            blockers = animation_production_blockers(
                animation_path,
                presentation_mode="motion_graphics_only",
                illustration_approval_file=illustration_path,
            )
        self.assertTrue(any("creator-approved public vector style" in item for item in blockers))

    def test_missing_approval_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            missing = Path(temporary) / "animation-production-approval.json"
            blockers = animation_production_blockers(missing)
        self.assertTrue(blockers)
        self.assertIn("Animation-only production is locked", blockers[0])

    def test_complete_genuine_animation_evidence_passes_with_approved_presenter_rig(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "animation-production-approval.json"
            path.write_text(json.dumps(valid_approval()), encoding="utf-8")
            rig = _write_approved_presenter_rig(root / "rig")
            result = require_approved_animation_production(
                path, presenter_rig_dir=rig
            )
        self.assertEqual(result["mode"], "animation_only")

    def test_missing_presenter_approval_blocks_complete_animation_evidence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "animation-production-approval.json"
            path.write_text(json.dumps(valid_approval()), encoding="utf-8")
            rig = root / "unapproved-rig"
            rig.mkdir()
            (rig / "character.json").write_text(
                json.dumps({"id": "violin-prince"}), encoding="utf-8"
            )
            (rig / "separation-report.json").write_text(json.dumps({
                "character_id": "violin-prince",
                "status": "approved_for_production",
                "needs_visual_review": False,
            }), encoding="utf-8")
            blockers = animation_production_blockers(path, presenter_rig_dir=rig)
        self.assertTrue(any(
            "presenter rig is not production-ready" in item.lower()
            and "missing creator production approval" in item.lower()
            for item in blockers
        ))

    def test_presenter_rig_approval_is_bound_to_the_current_separation_review(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "animation-production-approval.json"
            path.write_text(json.dumps(valid_approval()), encoding="utf-8")
            rig = _write_approved_presenter_rig(root / "rig")
            separation_path = rig / "separation-report.json"
            separation = json.loads(separation_path.read_text(encoding="utf-8"))
            separation["needs_visual_review"] = True
            separation["status"] = "candidate_ready_for_visual_review"
            separation_path.write_text(json.dumps(separation), encoding="utf-8")
            from procedural_daily_renderer import rig_bundle_sha256
            approval_path = rig / "production-approval.json"
            rig_approval = json.loads(approval_path.read_text(encoding="utf-8"))
            rig_approval["bundle_sha256"] = rig_bundle_sha256(rig)
            approval_path.write_text(json.dumps(rig_approval), encoding="utf-8")
            blockers = animation_production_blockers(path, presenter_rig_dir=rig)
        self.assertTrue(any(
            "still a visual-review candidate" in item for item in blockers
        ))

    def test_still_image_fallback_is_rejected(self):
        approval = valid_approval()
        approval["static_image_fallback_allowed"] = True
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "animation-production-approval.json"
            path.write_text(json.dumps(approval), encoding="utf-8")
            blockers = animation_production_blockers(path)
        self.assertTrue(any("Static-image fallback" in item for item in blockers))

    def test_missing_downloaded_shot_blocks_approval(self):
        approval = valid_approval()
        approval["test_evidence"]["downloaded_video_asset_count"] = 7
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "animation-production-approval.json"
            path.write_text(json.dumps(approval), encoding="utf-8")
            with self.assertRaises(AnimationProductionGateError):
                require_approved_animation_production(path)

    def test_complete_procedural_motion_evidence_passes_without_generated_video_assets(self):
        approval = valid_approval()
        approval["production_pipeline"] = "procedural_2d"
        evidence = approval["test_evidence"]
        evidence.pop("generated_video_asset_count")
        evidence.pop("downloaded_video_asset_count")
        evidence.pop("all_shots_have_video_assets")
        evidence.update({
            "render_mode": "procedural_2d",
            "rendered_shot_count": 8,
            "animated_stagecraft_scene_count": 8,
            "animated_stagecraft_object_count": 24,
            "animated_presenter_count": 6,
            "rendered_layer_count": 0,
            "music_sync_cue_count": 3,
            "music_sync_event_count": 3,
            "measured_audio_sync_verified": True,
        })
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "animation-production-approval.json"
            path.write_text(json.dumps(approval), encoding="utf-8")
            result = require_approved_animation_production(path)
        self.assertEqual(result["production_pipeline"], "procedural_2d")

    def test_procedural_static_layers_are_rejected(self):
        approval = valid_approval()
        approval["production_pipeline"] = "procedural_2d"
        evidence = approval["test_evidence"]
        for field in ("generated_video_asset_count", "downloaded_video_asset_count", "all_shots_have_video_assets"):
            evidence.pop(field, None)
        evidence.update({
            "render_mode": "procedural_2d",
            "rendered_shot_count": 8,
            "animated_stagecraft_scene_count": 8,
            "animated_stagecraft_object_count": 24,
            "animated_presenter_count": 6,
            "rendered_layer_count": 1,
            "music_sync_cue_count": 3,
            "music_sync_event_count": 3,
            "measured_audio_sync_verified": True,
        })
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "animation-production-approval.json"
            path.write_text(json.dumps(approval), encoding="utf-8")
            blockers = animation_production_blockers(path)
        self.assertTrue(any("zero generated still-image layers" in item for item in blockers))

    def test_procedural_evidence_without_measured_audio_sync_is_rejected(self):
        approval = valid_approval()
        approval["production_pipeline"] = "procedural_2d"
        evidence = approval["test_evidence"]
        for field in ("generated_video_asset_count", "downloaded_video_asset_count", "all_shots_have_video_assets"):
            evidence.pop(field, None)
        evidence.update({
            "render_mode": "procedural_2d",
            "rendered_shot_count": 8,
            "animated_stagecraft_scene_count": 8,
            "animated_stagecraft_object_count": 24,
            "animated_presenter_count": 6,
            "rendered_layer_count": 0,
            "music_sync_cue_count": 3,
            "music_sync_event_count": 2,
            "measured_audio_sync_verified": False,
        })
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "animation-production-approval.json"
            path.write_text(json.dumps(approval), encoding="utf-8")
            blockers = animation_production_blockers(path)
        self.assertTrue(any("measured audio-sync cues" in item for item in blockers))

    def test_legacy_daily_runner_stops_before_voice_or_image_work(self):
        from unittest.mock import patch

        import run_daily_plan as daily

        # Slot metadata is read first so the gate can select the correct
        # presentation mode. The mocked gate must still stop the run before
        # voice synthesis, research fetching or image work.
        with tempfile.TemporaryDirectory() as temporary:
            plan_path = Path(temporary) / "plan.json"
            plan_path.write_text(json.dumps({
                "slot_id": "legacy-single",
                "production_date": "2026-11-27",
                "narration_script": "The approved narration script.",
            }), encoding="utf-8")
            with (
                patch(
                    "animation_production_gate.require_approved_animation_production",
                    side_effect=AnimationProductionGateError(
                        "Genuine-animation production blocked by isolated test fixture."
                    ),
                ),
                patch.object(daily, "require_approved_own_voice") as own_voice,
            ):
                with self.assertRaisesRegex(daily.engine.PipelineError, "Genuine-animation production blocked"):
                    daily.run_daily_plan(plan_path)
                # The private own-voice gate runs first, before plan-path access or animation checks.
                own_voice.assert_called_once_with()


    def test_preview_only_sample_cannot_unlock_production(self):
        approval = valid_approval()
        approval["test_evidence"]["preview_only"] = True
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "animation-production-approval.json"
            path.write_text(json.dumps(approval), encoding="utf-8")
            blockers = animation_production_blockers(path)
        self.assertTrue(any("Preview-only animation evidence" in item for item in blockers))

    def test_test_audio_cannot_unlock_production(self):
        approval = valid_approval()
        approval["test_evidence"]["test_only_audio"] = True
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "animation-production-approval.json"
            path.write_text(json.dumps(approval), encoding="utf-8")
            blockers = animation_production_blockers(path)
        self.assertTrue(any("test-only audio" in item for item in blockers))

    def test_missing_approved_narration_blocks_production(self):
        approval = valid_approval()
        approval["test_evidence"]["approved_narration_present"] = False
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "animation-production-approval.json"
            path.write_text(json.dumps(approval), encoding="utf-8")
            blockers = animation_production_blockers(path)
        self.assertTrue(any("approved narration" in item for item in blockers))

    def test_renderer_only_evidence_cannot_unlock_production(self):
        approval = valid_approval()
        approval["test_evidence"]["evidence_scope"] = "animation_renderer_and_motion_verification_only"
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "animation-production-approval.json"
            path.write_text(json.dumps(approval), encoding="utf-8")
            blockers = animation_production_blockers(path)
        self.assertTrue(any("complete_production_sample" in item for item in blockers))

    def test_committed_preview_approval_remains_blocked(self):
        approval_path = Path(__file__).resolve().parents[1] / "animation-production-approval.json"
        blockers = animation_production_blockers(approval_path)
        self.assertTrue(blockers)
        self.assertTrue(any("Preview-only animation evidence" in item for item in blockers))

    def test_low_motion_coverage_is_rejected(self):
        approval = valid_approval()
        approval["test_evidence"]["motion_coverage"] = 0.20
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "animation-production-approval.json"
            path.write_text(json.dumps(approval), encoding="utf-8")
            blockers = animation_production_blockers(path)
        self.assertTrue(any("75 percent" in item for item in blockers))


if __name__ == "__main__":
    unittest.main()
