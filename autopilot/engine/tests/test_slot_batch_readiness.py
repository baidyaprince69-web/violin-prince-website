from __future__ import annotations
import json
import tempfile
import unittest
from pathlib import Path
from daily_readiness import evaluate_daily_batch_readiness, main as daily_readiness_main
from slot_registry import SLOT_CATALOG, load_daily_batch

class SlotBatchReadinessTests(unittest.TestCase):
    def _write(self, root: Path, relative: str, text: str) -> Path:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def _root(self, root: Path):
        self._write(root, "autopilot/engine/voiceover.py",
                    "def require_approved_own_voice(approval_file=None):\n    return True\n")
        self._write(root, "autopilot/engine/run.py",
                    "def require_approved_illustration_provider():\n    return True\n")
        self._write(root, "autopilot/engine/voice-approval.json", json.dumps({
            "schema_version": 1, "status": "approved", "provider": "private_qwen3",
            "voice_identity": "creator_own_voice_clone", "approved_by": "creator",
            "scope": "production narration through the private Qwen3 worker only",
            "bridge_test": {
                "public_bridge_run_id": 44514229249,
                "private_worker_run_id": 44514263171,
                "private_cleanup_run_id": 44517206357,
                "bridge_status": "passed",
                "exact_transcript_status": "verified_exact_transcript",
                "word_timing_method": "faster-whisper-cross-attention-dtw",
                "audio_checksum_status": "verified_sha256",
                "word_count": 35, "duration_min_seconds": 22, "duration_max_seconds": 23,
                "temporary_transfer_cleanup": "passed",
            },
            "publishing_enabled": False, "fallback_voice_allowed": False,
            "approval_date": "2026-11-19",
        }))
        self._write(root, "autopilot/engine/illustration-approval.json", json.dumps({
            "schema_version": 1, "status": "approved_for_preview", "provider": "local_vector",
            "scope": "preview_video_only", "renderer_version": "violin-prince-vector-illustrator-v1",
            "publishing_enabled": False,
            "test_evidence": {
                "workflow_run_id": 44524124774, "workflow_status": "success",
                "all_six_modes_passed": True, "story_profile_scenes_passed": True,
                "network_calls": False, "output_width": 1024, "output_height": 1792,
                "output_format": "JPEG",
                "modes": ["comparison", "cover_performance", "macro_illustration",
                          "mechanism_illustration", "melody_map", "waveform"],
            },
        }))
        self._write(root, "autopilot/engine/animation-production-approval.json", json.dumps({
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
        }))

        rig_root = root / "autopilot/engine/assets/characters/violin-prince-rig"
        rig_root.mkdir(parents=True, exist_ok=True)
        (rig_root / "torso.png").write_bytes(b"test-creator-reviewed-rig")
        (rig_root / "character.json").write_text(
            json.dumps({"id": "violin-prince"}), encoding="utf-8"
        )
        (rig_root / "separation-report.json").write_text(json.dumps({
            "character_id": "violin-prince",
            "status": "approved_for_production",
            "needs_visual_review": False,
        }), encoding="utf-8")
        from procedural_daily_renderer import rig_bundle_sha256
        (rig_root / "production-approval.json").write_text(json.dumps({
            "schema_version": 1,
            "status": "approved",
            "creator_approved": True,
            "bundle_sha256": rig_bundle_sha256(rig_root),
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

    def _batch(self, date: str):
        return {"production_date": date, "plans": [
            {"production_date": date, "slot_id": slot, "title": SLOT_CATALOG[slot],
             "narration_script": "A sample four-sentence narration for readiness."}
            for slot in SLOT_CATALOG
        ]}

    def test_valid_four_slot_batch_passes_preview_readiness(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._root(root)
            self._write(root, ".autopilot/daily-batches/2026-11-22.json",
                        json.dumps(self._batch("2026-11-22")))
            result = evaluate_daily_batch_readiness(root, today="2026-11-22")
        self.assertTrue(result["ready"], result["blockers"])
        self.assertEqual(result["slot_count"], 4)


    def test_explicit_creator_publication_scope_passes_readiness(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._root(root)
            approval_path = root / "autopilot/engine/illustration-approval.json"
            approval = json.loads(approval_path.read_text(encoding="utf-8"))
            approval.update({
                "status": "approved_for_publication",
                "scope": "public_youtube",
                "publishing_enabled": True,
                "creator_publication_approval": {
                    "approved": True,
                    "platform": "youtube",
                    "privacy_status": "public",
                    "no_private_preview_required": True,
                    "approval_statement": "Creator explicitly requested public YouTube publishing.",
                },
            })
            approval_path.write_text(json.dumps(approval), encoding="utf-8")
            self._write(root, ".autopilot/daily-batches/2026-11-22.json",
                        json.dumps(self._batch("2026-11-22")))
            result = evaluate_daily_batch_readiness(root, today="2026-11-22")
        self.assertTrue(result["ready"], result["blockers"])
        self.assertEqual(result["slot_count"], 4)

    def test_cli_accepts_batch_argument_and_runs_batch_readiness(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._root(root)
            self._write(root, ".autopilot/daily-batches/2026-11-22.json",
                        json.dumps(self._batch("2026-11-22")))
            result = daily_readiness_main([
                "--root", str(root),
                "--batch", ".autopilot/daily-batches/2026-11-22.json",
                "--today", "2026-11-22",
            ])
        self.assertEqual(result, 0)

    def test_checked_in_november_22_batch_has_two_complete_public_upload_plans(self):
        import run_daily_plan as daily

        project_root = Path(__file__).resolve().parents[3]
        batch_path = project_root / ".autopilot/daily-batches/2026-11-22.json"
        plans = load_daily_batch(batch_path, expected_date="2026-11-22")
        ready = [plan for plan in plans if plan.get("slot_status") == "ready"]
        blocked = [plan for plan in plans if plan.get("slot_status") == "blocked"]

        self.assertEqual(len(plans), 4)
        self.assertEqual(len(ready), 2)
        self.assertEqual(len(blocked), 2)
        for plan in ready:
            script = str(plan.get("narration_script") or "")
            self.assertEqual(daily.engine.narration_word_count(script), 35, plan["slot_id"])
            self.assertEqual(daily.engine.narration_validation_error(script), "", plan["slot_id"])
            self.assertEqual(len(daily.engine.narration_sentences(script)), 4, plan["slot_id"])
            self.assertEqual(daily.engine.validate_creative_plan(plan), [], plan["slot_id"])
            self.assertEqual(plan["publish_metadata"]["privacy_status"], "public", plan["slot_id"])
            self.assertEqual({item["sentence_number"] for item in plan["narration_evidence"]}, {2, 3, 4})
            self.assertGreaterEqual(len(plan["sources"]), 2)

    def test_missing_animation_approval_blocks_old_picture_pipeline(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._root(root)
            (root / "autopilot/engine/animation-production-approval.json").unlink()
            self._write(root, ".autopilot/daily-batches/2026-11-22.json",
                        json.dumps(self._batch("2026-11-22")))
            result = evaluate_daily_batch_readiness(root, today="2026-11-22")
        self.assertFalse(result["ready"])
        self.assertTrue(any("Animation-only production is locked" in item for item in result["blockers"]))

    def test_missing_presenter_approval_blocks_four_slot_readiness(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._root(root)
            approval = root / "autopilot/engine/assets/characters/violin-prince-rig/production-approval.json"
            approval.unlink()
            self._write(root, ".autopilot/daily-batches/2026-11-22.json",
                        json.dumps(self._batch("2026-11-22")))
            result = evaluate_daily_batch_readiness(root, today="2026-11-22")
        self.assertFalse(result["ready"])
        self.assertTrue(any(
            "presenter rig is not production-ready" in item.lower()
            and "missing creator production approval" in item.lower()
            for item in result["blockers"]
        ))

    def test_static_image_fallback_cannot_be_approved_as_animation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._root(root)
            approval_path = root / "autopilot/engine/animation-production-approval.json"
            approval = json.loads(approval_path.read_text(encoding="utf-8"))
            approval["static_image_fallback_allowed"] = True
            approval_path.write_text(json.dumps(approval), encoding="utf-8")
            self._write(root, ".autopilot/daily-batches/2026-11-22.json",
                        json.dumps(self._batch("2026-11-22")))
            result = evaluate_daily_batch_readiness(root, today="2026-11-22")
        self.assertFalse(result["ready"])
        self.assertTrue(any("Static-image fallback" in item for item in result["blockers"]))

    def test_wrong_date_batch_is_blocked(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._root(root)
            self._write(root, ".autopilot/daily-batches/2026-11-22.json",
                        json.dumps(self._batch("2026-11-21")))
            result = evaluate_daily_batch_readiness(root, today="2026-11-22")
        self.assertFalse(result["ready"])
        self.assertTrue(any("production_date" in item for item in result["blockers"]))

if __name__ == "__main__":
    unittest.main()
