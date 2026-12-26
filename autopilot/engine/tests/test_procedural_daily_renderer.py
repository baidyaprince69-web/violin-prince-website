from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from procedural_daily_renderer import (
    ProceduralDailyRenderError,
    align_director_music_sync_cues,
    performance_event_provenance,
    creator_preferences_for_slot,
    render_procedural_daily_video,
    require_approved_presenter_rig,
    verify_real_performance_motion_tracks,
    rig_bundle_sha256,
    full_body_evidence_sha256,
    _validated_batch_director_plan,
)


def _build_approved_rig(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "torso.png").write_bytes(b"test-rig-asset")
    (root / "character.json").write_text(json.dumps({
        "id": "violin-prince",
        "layers": [{"src": "torso.png"}],
        "expressions": {},
        "pose_assets": {},
    }), encoding="utf-8")
    (root / "separation-report.json").write_text(json.dumps({
        "character_id": "violin-prince",
        "status": "approved_for_production",
        "needs_visual_review": False,
    }), encoding="utf-8")
    review = {
        "source_artwork_preserved": True,
        "face_and_head_alignment_reviewed": True,
        "arm_joint_alignment_reviewed": True,
        "hand_articulation_reviewed": True,
        "occlusion_reviewed": True,
        "motion_preview_reviewed": True,
    }
    approval = {
        "schema_version": 1,
        "status": "approved",
        "creator_approved": True,
        "bundle_sha256": rig_bundle_sha256(root),
        "approved_slots": ["music-secrets", "production-tech", "melody-stories"],
        "review": review,
    }
    (root / "production-approval.json").write_text(json.dumps(approval), encoding="utf-8")
    return root


def _build_approved_full_body_rig(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    required_joints = [
        "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle"
    ]
    for name in ("torso.png", "violin-prop.webp", "bow-prop.png"):
        (root / name).write_bytes(("asset:" + name).encode("utf-8"))
    (root / "character.json").write_text(json.dumps({
        "id": "violin-prince",
        "layers": [{"id": "torso", "role": "torso", "src": "torso.png"}],
        "expressions": {},
        "pose_assets": {},
        "props": {
            "violin": {"src": "violin-prop.webp"},
            "bow": {"src": "bow-prop.png"},
        },
        "performance": {
            "schema": "violin-prince-fullbody-performance-v3",
            "instrument_performance": True,
            "review_required": False,
            "joint_surface_roles": required_joints,
            "fingering_segment_roles": [
                f"finger_{finger}{suffix}"
                for finger in ("index", "middle", "ring", "little")
                for suffix in ("", "_middle", "_tip")
            ],
        },
    }), encoding="utf-8")
    (root / "separation-report.json").write_text(json.dumps({
        "character_id": "violin-prince",
        "status": "approved_for_production",
        "needs_visual_review": False,
    }), encoding="utf-8")
    regions = {name: {"status": "created"} for name in required_joints}
    (root / "full-body-performance-report.json").write_text(json.dumps({
        "source_aligned_joint_surface_art": {
            "joint_surface_articulated_layer_count": 6,
            "regions": regions,
        },
        "premium_character_quality_gate": {
            "status": "passed",
            "release_blockers": [],
        },
        "finger_segment_quality": {"chain_count": 4},
    }), encoding="utf-8")
    review = {
        "source_artwork_preserved": True,
        "face_and_head_alignment_reviewed": True,
        "arm_joint_alignment_reviewed": True,
        "hand_articulation_reviewed": True,
        "occlusion_reviewed": True,
        "motion_preview_reviewed": True,
        "lower_body_joint_artwork_reviewed": True,
        "upper_body_arm_bridge_reviewed": True,
        "head_neck_expression_continuity_reviewed": True,
        "fingerboard_fingering_artwork_reviewed": True,
        "bow_hand_contact_reviewed": True,
        "violin_bow_prop_alignment_reviewed": True,
        "full_frame_occlusion_reviewed": True,
    }
    approval = {
        "schema_version": 1,
        "status": "approved",
        "creator_approved": True,
        "approved_by": "creator",
        "approved_at": "2026-12-13",
        "approval_statement": "I reviewed this exact full-body rig and approve it for the real-performance slot.",
        "bundle_sha256": rig_bundle_sha256(root),
        "quality_report_sha256": full_body_evidence_sha256(root / "full-body-performance-report.json"),
        "approved_slots": ["real-performance"],
        "review": review,
    }
    (root / "production-approval.json").write_text(json.dumps(approval), encoding="utf-8")
    return root


def _valid_director_plan() -> dict:
    fixture = Path(__file__).resolve().parent / "fixtures" / "master-director-procedural-demo.json"
    plan = json.loads(fixture.read_text(encoding="utf-8"))
    plan["_director_provider"] = {"contract_version": "violin-prince-master-director-v3"}
    return plan



class ProceduralDailyRendererTests(unittest.TestCase):
    def test_midi_and_recorded_performance_event_maps_keep_distinct_provenance(self):
        midi = performance_event_provenance({
            "performance_mode": "midi_arrangement",
            "performance_source": "midi:builtin-sampled-violin-arrangement.mid",
        })
        self.assertEqual(midi["performance_mode"], "midi_arrangement")
        self.assertEqual(midi["source"], "midi:builtin-sampled-violin-arrangement.mid")
        self.assertEqual(midi["event_map_source"], "validated_midi_arrangement_sidecar")

        recorded = performance_event_provenance({
            "performance_mode": "creator_recorded_performance",
            "note_analysis": {"source": "creator_uploaded_pcm_autocorrelation"},
        })
        self.assertEqual(recorded["performance_mode"], "creator_recorded_performance")
        self.assertEqual(recorded["source"], "creator_uploaded_pcm_autocorrelation")
        self.assertEqual(recorded["event_map_source"], "creator_recording_pitch_analysis")

    def test_midi_event_map_refuses_missing_or_non_midi_source_identity(self):
        for source in ("", "recording.wav", "creator-uploaded-audio"):
            with self.subTest(source=source):
                with self.assertRaisesRegex(
                    ProceduralDailyRenderError,
                    "original MIDI source identity",
                ):
                    performance_event_provenance({
                        "performance_mode": "midi_arrangement",
                        "performance_source": source,
                    })
    def test_slot_preferences_preserve_one_character_but_change_direction(self):
        music = creator_preferences_for_slot("music-secrets")
        tech = creator_preferences_for_slot("production-tech")
        story = creator_preferences_for_slot("melody-stories")
        self.assertEqual(music["canonical_character"], "Violin Prince")
        self.assertEqual(tech["canonical_character"], "Violin Prince")
        self.assertEqual(story["canonical_character"], "Violin Prince")
        self.assertNotEqual(music["category_direction"], tech["category_direction"])
        self.assertNotEqual(tech["category_direction"], story["category_direction"])
        self.assertFalse(music["static_image_slideshows_allowed"])

    def test_real_performance_waits_for_the_full_body_violin_rig(self):
        with self.assertRaisesRegex(ProceduralDailyRenderError, "full-body presenter gate is closed: missing character specification"):
            require_approved_presenter_rig("unused", slot_id="real-performance")

    def test_full_body_production_gate_requires_all_joint_art_and_quality_evidence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = _build_approved_full_body_rig(Path(temporary) / "full-body")
            approval = require_approved_presenter_rig(root, slot_id="real-performance")
            self.assertEqual(approval["status"], "approved")
            self.assertIn("real-performance", approval["approved_slots"])

            report_path = root / "full-body-performance-report.json"
            report = json.loads(report_path.read_text(encoding="utf-8"))
            report["source_aligned_joint_surface_art"]["joint_surface_articulated_layer_count"] = 0
            report_path.write_text(json.dumps(report), encoding="utf-8")
            approval_path = root / "production-approval.json"
            approval = json.loads(approval_path.read_text(encoding="utf-8"))
            approval["quality_report_sha256"] = full_body_evidence_sha256(report_path)
            approval_path.write_text(json.dumps(approval), encoding="utf-8")
            with self.assertRaisesRegex(ProceduralDailyRenderError, "six approved source-aligned"):
                require_approved_presenter_rig(root, slot_id="real-performance")

    def test_full_body_creator_approval_rejects_a_changed_technical_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = _build_approved_full_body_rig(Path(temporary) / "full-body")
            report_path = root / "full-body-performance-report.json"
            report = json.loads(report_path.read_text(encoding="utf-8"))
            report["finger_segment_quality"] = {"chain_count": 3}
            report_path.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaisesRegex(
                ProceduralDailyRenderError, "does not match the current technical QA report"
            ):
                require_approved_presenter_rig(root, slot_id="real-performance")

    def test_full_body_fingerprint_ignores_only_derived_review_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = _build_approved_full_body_rig(Path(temporary) / "full-body")
            original = rig_bundle_sha256(root)

            report_path = root / "full-body-performance-report.json"
            original_evidence = full_body_evidence_sha256(report_path)
            report = json.loads(report_path.read_text(encoding="utf-8"))
            report["premium_character_quality_gate"]["status"] = "passed"
            report["premium_character_quality_gate"]["release_blockers"] = []
            report["creator_visual_review"] = {"status": "approved"}
            report["visual_review_required"] = False
            report["status"] = "creator_approved_full_body_performance_rig_ready_for_production"
            report_path.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(full_body_evidence_sha256(report_path), original_evidence)

            separation_path = root / "separation-report.json"
            separation = json.loads(separation_path.read_text(encoding="utf-8"))
            separation["status"] = "approved_for_production"
            separation["needs_visual_review"] = False
            separation_path.write_text(json.dumps(separation), encoding="utf-8")
            self.assertEqual(rig_bundle_sha256(root), original)

            separation["mean_confidence"] = {"body_mean": 0.50}
            separation_path.write_text(json.dumps(separation), encoding="utf-8")
            self.assertNotEqual(rig_bundle_sha256(root), original)

            report["finger_segment_quality"] = {"chain_count": 3}
            report_path.write_text(json.dumps(report), encoding="utf-8")
            self.assertNotEqual(full_body_evidence_sha256(report_path), original_evidence)

    def test_full_body_approval_requires_upper_body_and_head_review_fields(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = _build_approved_full_body_rig(Path(temporary) / "full-body")
            approval_path = root / "production-approval.json"
            approval = json.loads(approval_path.read_text(encoding="utf-8"))
            approval["review"]["upper_body_arm_bridge_reviewed"] = False
            approval["review"]["head_neck_expression_continuity_reviewed"] = False
            approval_path.write_text(json.dumps(approval), encoding="utf-8")
            with self.assertRaisesRegex(ProceduralDailyRenderError, "creator approval is incomplete"):
                require_approved_presenter_rig(root, slot_id="real-performance")

    def test_missing_creator_rig_approval_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "character.json").write_text('{"id":"violin-prince"}', encoding="utf-8")
            (root / "separation-report.json").write_text('{"character_id":"violin-prince"}', encoding="utf-8")
            with self.assertRaisesRegex(ProceduralDailyRenderError, "missing creator production approval"):
                require_approved_presenter_rig(root, slot_id="production-tech")

    def test_candidate_rig_waiting_for_visual_review_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = _build_approved_rig(Path(temporary) / "rig")
            report_path = root / "separation-report.json"
            report = json.loads(report_path.read_text(encoding="utf-8"))
            report["status"] = "candidate_ready_for_visual_review"
            report["needs_visual_review"] = True
            report_path.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaisesRegex(ProceduralDailyRenderError, "still a visual-review candidate"):
                require_approved_presenter_rig(root, slot_id="music-secrets")

    def test_changed_rig_bytes_invalidate_creator_approval(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = _build_approved_rig(Path(temporary) / "rig")
            (root / "torso.png").write_bytes(b"changed-after-approval")
            with self.assertRaisesRegex(ProceduralDailyRenderError, "does not match the current source assets"):
                require_approved_presenter_rig(root, slot_id="music-secrets")

    def test_music_sync_cues_snap_to_measured_beats_including_looped_audio(self):
        plan = _valid_director_plan()
        timing = {
            "status": "analysed",
            "source": "decoded_audio_spectral_flux_autocorrelation",
            "duration_seconds": 24.0,
            "bpm": 120.0,
            "beat_times": [index * 0.5 for index in range(48)],
            "onsets": [],
        }
        report = align_director_music_sync_cues(plan, timing)
        cues = plan["edit_direction"]["music_sync_cues"]
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["method"], "decoded_audio_spectral_flux")
        self.assertEqual(report["cue_count"], 3)
        self.assertEqual([cue["time_seconds"] for cue in cues], [8.0, 16.0, 28.0])
        self.assertEqual(cues[2]["audio_loop_index"], 1)
        self.assertEqual(cues[2]["source_time_seconds"], 4.0)
        self.assertTrue(all(cue["timing_source"] == "decoded_audio_beat_grid" for cue in cues))

    def test_music_sync_distinguishes_declared_arrangement_map_from_waveform_analysis(self):
        plan = _valid_director_plan()
        timing = {
            "status": "metadata_verified",
            "source": "declared_bpm_and_arrangement_event_map",
            "duration_seconds": 24.0,
            "bpm": 120.0,
            "beat_times": [index * 0.5 for index in range(48)],
            "onsets": [],
        }
        report = align_director_music_sync_cues(plan, timing)
        self.assertEqual(report["method"], "verified_audio_arrangement_event_map")
        self.assertTrue(all(
            cue["timing_source"] == "verified_audio_arrangement_event_map"
            for cue in plan["edit_direction"]["music_sync_cues"]
        ))

    def test_music_sync_distinguishes_waveform_phase_with_declared_tempo(self):
        plan = _valid_director_plan()
        timing = {
            "status": "metadata_guided",
            "source": "declared_tempo_with_decoded_audio_phase",
            "duration_seconds": 24.0,
            "bpm": 120.0,
            "beat_times": [index * 0.5 for index in range(48)],
            "onsets": [],
        }
        report = align_director_music_sync_cues(plan, timing)
        self.assertEqual(report["method"], "decoded_audio_phase_with_declared_tempo")
        self.assertTrue(all(
            cue["timing_source"] == "decoded_audio_phase_grid"
            for cue in plan["edit_direction"]["music_sync_cues"]
        ))

    def test_music_sync_refuses_missing_or_low_evidence_timing(self):
        plan = _valid_director_plan()
        with self.assertRaisesRegex(ProceduralDailyRenderError, "supported waveform-derived or verified arrangement timing source"):
            align_director_music_sync_cues(plan, {"duration_seconds": 24.0, "beat_times": [], "onsets": []})

    def test_music_sync_refuses_a_director_cue_far_from_measured_events(self):
        plan = _valid_director_plan()
        plan["edit_direction"]["music_sync_cues"][0]["time_seconds"] = 8.7
        timing = {
            "status": "analysed", "source": "decoded_audio_spectral_flux_autocorrelation", "duration_seconds": 24.0, "bpm": 30.0,
            "beat_times": [0.0, 2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 14.0, 16.0, 18.0, 20.0, 22.0],
            "onsets": [],
        }
        with self.assertRaisesRegex(ProceduralDailyRenderError, "no distinct measured audio event"):
            align_director_music_sync_cues(plan, timing)

    def test_real_performance_motion_gate_requires_23_tracks_per_shot(self):
        shot_count = 5
        timing_source = "decoded_audio_spectral_flux_autocorrelation"
        report = {
            "presenter_music_sync_track_count": shot_count * 23,
            "presenter_bow_stroke_track_count": shot_count * 3,
            "presenter_finger_note_track_count": shot_count * 12,
            "presenter_body_balance_track_count": shot_count * 2,
            "presenter_weight_shift_track_count": shot_count * 6,
            "presenter_sync_timing_sources": [timing_source],
        }
        verified = verify_real_performance_motion_tracks(
            report, shot_count=shot_count, timing_source=timing_source
        )
        self.assertEqual(verified["status"], "passed")
        self.assertEqual(verified["presenter_music_sync_track_count"], 115)

        for field in (
            "presenter_music_sync_track_count",
            "presenter_bow_stroke_track_count",
            "presenter_finger_note_track_count",
            "presenter_body_balance_track_count",
            "presenter_weight_shift_track_count",
        ):
            incomplete = dict(report)
            incomplete[field] -= 1
            with self.subTest(field=field):
                with self.assertRaisesRegex(ProceduralDailyRenderError, field):
                    verify_real_performance_motion_tracks(
                        incomplete, shot_count=shot_count, timing_source=timing_source
                    )

        with self.assertRaisesRegex(ProceduralDailyRenderError, "exact audio timing source"):
            verify_real_performance_motion_tracks(
                {**report, "presenter_sync_timing_sources": ["declared_bpm"]},
                shot_count=shot_count,
                timing_source=timing_source,
            )

    def test_one_authoritative_publisher_is_only_allowed_for_evergreen_plan(self):
        from procedural_daily_renderer import _minimum_verified_publisher_count

        evergreen = {
            "evidence_mode": "evergreen_reference",
            "content_origin": "ai_original_evergreen_explainer",
        }
        curated_evergreen = {
            "evidence_mode": "evergreen_reference",
            "content_origin": "curated_deterministic_evergreen_explainer",
        }
        news = {
            "evidence_mode": "news",
            "content_origin": "source_verified_current_story",
        }
        self.assertEqual(_minimum_verified_publisher_count(evergreen), 1)
        self.assertEqual(_minimum_verified_publisher_count(curated_evergreen), 1)
        self.assertEqual(_minimum_verified_publisher_count(news), 2)
        with self.assertRaisesRegex(ProceduralDailyRenderError, "requires both"):
            _minimum_verified_publisher_count({
                "evidence_mode": "evergreen_reference",
                "content_origin": "source_verified_current_story",
            })
        with self.assertRaisesRegex(ProceduralDailyRenderError, "requires both"):
            _minimum_verified_publisher_count({
                "evidence_mode": "news",
                "content_origin": "curated_deterministic_evergreen_explainer",
            })

    def test_daily_renderer_rejects_review_only_3d_supporting_characters(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            audio, narration = root / "bed.wav", root / "narration.wav"
            audio.write_bytes(b"audio")
            narration.write_bytes(b"narration")
            director = _valid_director_plan()
            director["storyboard"]["shots"][0]["supporting_character_scene"] = {
                "left_role": "educator",
                "right_role": "musician",
                "musician_action": "listening",
                "reason": "A review-only supporting pair demonstrates the manual preview route.",
            }
            plan = {
                "production_date": "2026-12-18",
                "slot_id": "real-performance",
                "title": "Creator violin example",
                "topic": "A recording-based violin example",
                "narration_script": "A verified four-sentence narration script.",
            }
            director["production_binding"] = {
                field: plan[field]
                for field in ("production_date", "slot_id", "title", "topic", "narration_script")
            }
            plan["master_director_plan"] = director
            render_calls = []
            engine = SimpleNamespace(
                W=720, H=1280, FPS=25,
                PACKAGE=root / "package", OUT=root / "output", WORK=root / "work",
            )
            with self.assertRaisesRegex(
                ProceduralDailyRenderError,
                "does not enable review-only 3D supporting characters",
            ):
                render_procedural_daily_video(
                    engine,
                    plan,
                    [
                        {"source_id": "S1", "publisher_domain": "one.example"},
                        {"source_id": "S2", "publisher_domain": "two.example"},
                    ],
                    audio,
                    narration,
                    {"subtitle_cues": [], "word_cues": []},
                    render_function=lambda *args, **kwargs: render_calls.append((args, kwargs)),
                )
            self.assertEqual(render_calls, [])

    def test_daily_renderer_uses_verified_story_sources_and_motion_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            rig = _build_approved_rig(root / "rig")
            package = root / "package"
            output = root / "output"
            work = root / "work"
            package.mkdir()
            output.mkdir()
            work.mkdir()
            audio = root / "bed.wav"
            narration = root / "narration.wav"
            audio.write_bytes(b"audio")
            narration.write_bytes(b"narration")
            video = output / "violin-prince-short.mp4"
            video.write_bytes(b"x" * 200000)
            director = _valid_director_plan()
            plan = {
                "production_date": "2026-11-24",
                "slot_id": "production-tech",
                "title": "Test studio story",
                "topic": "A verified studio tool",
                "narration_script": "A four sentence script.",
                "production_authorization": {
                    "mode": "approved_public_motion_graphics",
                    "visual_provider": "local_vector",
                    "illustration_approval_sha256": "a" * 64,
                },
            }
            director["production_binding"] = {
                field: plan[field]
                for field in ("production_date", "slot_id", "title", "topic", "narration_script")
            }
            plan["master_director_plan"] = director

            def render(*args, **kwargs):
                self.assertEqual(args[2], [])
                self.assertIsNone(kwargs["rig_bundle_dir"])
                self.assertTrue(kwargs["production_mode"])
                shots = director["storyboard"]["shots"]
                qa = {
                    "status": "passed", "width": 720, "height": 1280,
                    "video_codec": "h264", "audio_sample_rate": 48000,
                    "fps": 25.0, "duration_seconds": 32.0,
                }
                return {
                    "status": "passed", "render_mode": "procedural_2d",
                    "shot_count": len(shots), "animated_presenter_count": 0,
                    "rendered_layer_count": 0,
                    "motion_report": {
                        "status": "passed", "animated_stagecraft_scene_count": len(shots),
                        "animated_stagecraft_object_count": len(shots) * 3,
                        "animated_presenter_count": 0, "rendered_layer_count": 0,
                        "music_sync_event_count": 3,
                    },
                    "final_video_qa": qa, "publish_ready": True, "output": str(video),
                }

            engine = SimpleNamespace(
                W=720, H=1280, FPS=25, PACKAGE=package, OUT=output, WORK=work
            )
            result = render_procedural_daily_video(
                engine, plan,
                [{"source_id": "S1", "publisher_domain": "one.example"},
                 {"source_id": "S2", "publisher_domain": "two.example"}],
                audio, narration, {"subtitle_cues": [], "word_cues": []},
                beat_analysis={"status":"metadata_verified","source":"declared_bpm_and_arrangement_event_map","duration_seconds":24.0,"bpm":120.0,"beat_times":[index * 0.5 for index in range(48)],"onsets":[]},
                render_function=render,
                rig_bundle_dir=rig,
            )
            self.assertEqual(result["render_mode"], "procedural_2d")
            self.assertEqual(result["duration_seconds"], 32.0)
            self.assertEqual(result["music_sync_report"]["rendered_motion_track_count"], 3)
            self.assertTrue(result["music_sync_report"]["measured_audio_sync_verified"])
            self.assertEqual(result["character_count"], 0)
            self.assertEqual(plan["procedural_director_manifest"]["rendered_layer_count"], 0)
            self.assertTrue((package / "master-director" / "master-director-plan.json").is_file())
            self.assertTrue((output / "master-director-render-report.json").is_file())


    def test_batch_director_binding_must_match_the_exact_story_and_narration(self):
        batch_plan = {
            "production_date": "2026-11-26",
            "slot_id": "production-tech",
            "title": "Verified studio story",
            "topic": "A specific verified audio tool",
            "narration_script": "The approved narration script.",
            "production_authorization": {
                "mode": "approved_public_motion_graphics",
                "visual_provider": "local_vector",
                "illustration_approval_sha256": "a" * 64,
            },
        }
        director = _valid_director_plan()
        director["production_binding"] = {
            field: batch_plan[field]
            for field in ("production_date", "slot_id", "title", "topic", "narration_script")
        }
        batch_plan["master_director_plan"] = director

        accepted = _validated_batch_director_plan(batch_plan)
        self.assertEqual(
            accepted["_director_provider"]["provider"],
            "chatgpt-global-director",
        )
        self.assertEqual(
            accepted["_director_provider"]["contract_version"],
            "violin-prince-master-director-v3",
        )

        batch_plan["narration_script"] = "A changed narration script."
        with self.assertRaisesRegex(ProceduralDailyRenderError, "production_binding.narration_script"):
            _validated_batch_director_plan(batch_plan)

    def test_legacy_deterministic_educational_plan_refreshes_current_visual_contracts(self):
        batch_plan = {
            "production_date": "2026-12-20",
            "slot_id": "music-secrets",
            "title": "Why Violin Vibrato Changes Tone",
            "topic": "How violin vibrato affects pitch and timbre",
            "hook": "Can violin vibrato change more than pitch?",
            "core_claim": "Violin vibrato can shape timbre alongside pitch.",
            "narration_script": (
                "Vibrato rocks the stopping finger along the string. "
                "This changes pitch continuously around the note. "
                "The same motion also shifts spectral balance and amplitude. "
                "Vibrato therefore shapes tone as well as pitch."
            ),
            "target_duration_seconds": 24,
            "scenes": [
                {
                    "caption": "VIBRATO CHANGES MORE THAN PITCH",
                    "image_prompt": "An anatomically clear violin fingerboard and stopping finger.",
                },
                {
                    "caption": "PITCH AND SPECTRUM BOTH MOVE",
                    "image_prompt": "A violin harmonic spectrum with two vibrato phases.",
                },
                {
                    "caption": "VIBRATO SHAPES THE TONE",
                    "image_prompt": "A complete illustrated violin and bow.",
                },
            ],
            "director_origin": "unattended_global_director",
            "production_authorization": {
                "mode": "approved_public_motion_graphics",
                "visual_provider": "local_vector",
                "illustration_approval_sha256": "c" * 64,
            },
        }
        legacy_director = _valid_director_plan()
        legacy_director["_director_provider"] = {
            "provider": "deterministic_procedural_fallback",
            "model_selection": "local_storyboard_template_v1",
            "fallback_reason": "A previous FreeLLMAPI provider outage.",
            "contract_version": "violin-prince-master-director-v3",
        }
        legacy_director["production_binding"] = {
            field: batch_plan[field]
            for field in ("production_date", "slot_id", "title", "topic", "narration_script")
        }
        for shot in legacy_director["storyboard"]["shots"]:
            for field in (
                "strict_visual_requirements",
                "required_visual_concepts",
                "preferred_visual_libraries",
                "required_vector_mode",
            ):
                shot.pop(field, None)
        batch_plan["master_director_plan"] = legacy_director

        accepted = _validated_batch_director_plan(batch_plan)
        shots = accepted["storyboard"]["shots"]
        expected_contracts = [
            ("vibrato-fingerboard", "vibrato_fingerboard"),
            ("vibrato-fingerboard", "vibrato_fingerboard"),
            ("vibrato-spectrum", "vibrato_spectrum"),
            ("vibrato-spectrum", "vibrato_spectrum"),
            ("violin-performance", "cover_performance"),
            ("violin-performance", "cover_performance"),
        ]
        self.assertEqual(len(shots), len(expected_contracts))
        for shot, (concept, mode) in zip(shots, expected_contracts):
            self.assertIs(shot["strict_visual_requirements"], True)
            self.assertEqual(shot["required_visual_concepts"], [concept])
            self.assertEqual(shot["required_vector_mode"], mode)
            self.assertTrue(shot["preferred_visual_libraries"])
        self.assertEqual(
            accepted["batch_visual_contract_refresh"]["status"],
            "refreshed",
        )
        self.assertIs(
            accepted["batch_visual_contract_refresh"]["external_inference_used"],
            False,
        )
        self.assertEqual(accepted["production_binding"], legacy_director["production_binding"])
        self.assertEqual(
            accepted["_director_provider"]["provider"],
            "unattended-global-director",
        )

    def test_educational_batch_director_selects_hash_authorized_graphics_only(self):
        batch_plan = {
            "production_date": "2026-11-26",
            "slot_id": "music-secrets",
            "title": "Verified violin acoustics",
            "topic": "A specific violin acoustics lesson",
            "narration_script": "The approved narration script.",
            "production_authorization": {
                "mode": "approved_public_motion_graphics",
                "visual_provider": "local_vector",
                "illustration_approval_sha256": "a" * 64,
            },
        }
        director = _valid_director_plan()
        director["production_binding"] = {
            field: batch_plan[field]
            for field in ("production_date", "slot_id", "title", "topic", "narration_script")
        }
        batch_plan["master_director_plan"] = director

        accepted = _validated_batch_director_plan(batch_plan)

        self.assertEqual(accepted["presenter_mode"], "motion_graphics_only")
        self.assertIs(accepted["preview_only"], False)
        self.assertEqual(accepted["production_authorization"], batch_plan["production_authorization"])
        self.assertEqual(len(accepted["edit_direction"]["music_sync_cues"]), 3)
        self.assertTrue(all(
            shot["character_action"]["visible"] is False
            for shot in accepted["storyboard"]["shots"]
        ))

    def test_educational_render_uses_no_rig_and_requires_real_audio_sync_tracks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package, output, work = root / "package", root / "output", root / "work"
            for folder in (package, output, work):
                folder.mkdir()
            audio, narration = root / "audio.wav", root / "narration.wav"
            audio.write_bytes(b"approved ambient soundtrack bytes")
            narration.write_bytes(b"approved private Qwen narration bytes")
            authorization = {
                "mode": "approved_public_motion_graphics",
                "visual_provider": "local_vector",
                "illustration_approval_sha256": "b" * 64,
            }
            plan = {
                "production_date": "2026-11-27",
                "slot_id": "music-secrets",
                "title": "Why Violins Need a Wooden Body",
                "topic": "The bridge and body transmit string vibration",
                "narration_script": "The approved narration script.",
                "production_authorization": authorization,
            }
            director = _valid_director_plan()
            director["production_binding"] = {
                field: plan[field]
                for field in ("production_date", "slot_id", "title", "topic", "narration_script")
            }
            plan["master_director_plan"] = director
            captured = {}

            def render(*args, **kwargs):
                captured["rig_bundle_dir"] = kwargs.get("rig_bundle_dir")
                captured["director_plan"] = args[1]
                destination = Path(kwargs["output_video"])
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(b"x" * 200000)
                shots = args[1]["storyboard"]["shots"]
                qa = {
                    "status": "passed", "width": 720, "height": 1280,
                    "video_codec": "h264", "audio_sample_rate": 48000,
                    "fps": 25.0, "duration_seconds": 32.0,
                }
                motion = {
                    "status": "passed",
                    "animated_stagecraft_scene_count": len(shots),
                    "animated_stagecraft_object_count": len(shots) * 3,
                    "animated_presenter_count": 0,
                    "rendered_layer_count": 0,
                    "music_sync_event_count": 3,
                }
                return {
                    "status": "passed", "render_mode": "procedural_2d",
                    "shot_count": len(shots), "motion_report": motion,
                    "final_video_qa": qa, "publish_ready": True,
                    "output": str(destination),
                }

            engine = SimpleNamespace(
                W=720, H=1280, FPS=25, PACKAGE=package, OUT=output, WORK=work
            )
            result = render_procedural_daily_video(
                engine,
                plan,
                [{"source_id": "S1", "publisher_domain": "one.example"},
                 {"source_id": "S2", "publisher_domain": "two.example"}],
                audio,
                narration,
                {"subtitle_cues": [], "word_cues": []},
                beat_analysis={
                    "status": "analysed",
                    "source": "decoded_audio_spectral_flux_autocorrelation",
                    "duration_seconds": 32.0,
                    "bpm": 120.0,
                    "beat_times": [index * 0.5 for index in range(64)],
                    "onsets": [],
                },
                render_function=render,
                director_output_dir=package / "master-director",
            )

        self.assertIsNone(captured["rig_bundle_dir"])
        self.assertEqual(captured["director_plan"]["presenter_mode"], "motion_graphics_only")
        self.assertTrue(all(
            shot["character_action"]["visible"] is False
            for shot in captured["director_plan"]["storyboard"]["shots"]
        ))
        self.assertEqual(result["character_count"], 0)
        self.assertEqual(result["music_sync_report"]["rendered_motion_track_count"], 3)
        self.assertTrue(result["music_sync_report"]["measured_audio_sync_verified"])

    def test_scheduled_batch_requires_pre_authored_director_plan_without_copilot_fallback(self):
        batch_plan = {
            "production_date": "2026-11-26",
            "slot_id": "production-tech",
            "title": "Verified studio story",
            "topic": "A specific verified audio tool",
            "narration_script": "The approved narration script.",
        }
        with self.assertRaisesRegex(ProceduralDailyRenderError, "does not call an external Copilot provider"): 
            _validated_batch_director_plan(batch_plan)

    def test_real_performance_attaches_full_body_and_measured_note_events_to_each_shot(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            rig = _build_approved_full_body_rig(root / "rig")
            package, output, work = root / "package", root / "output", root / "work"
            for folder in (package, output, work):
                folder.mkdir()
            audio, narration = root / "audio.wav", root / "voice.wav"
            audio.write_bytes(b"creator pcm bytes")
            narration.write_bytes(b"narration")
            video = output / "violin-prince-short.mp4"
            video.write_bytes(b"x" * 200000)
            director = _valid_director_plan()
            captured = {}

            def generate(*args, **kwargs):
                return director

            def render(*args, **kwargs):
                captured["director"] = args[1]
                shots = args[1]["storyboard"]["shots"]
                return {
                    "status": "passed",
                    "render_mode": "procedural_2d",
                    "shot_count": len(shots),
                    "animated_presenter_count": len(shots),
                    "rendered_layer_count": 0,
                    "motion_report": {
                        "status": "passed",
                        "animated_stagecraft_scene_count": len(shots),
                        "animated_stagecraft_object_count": len(shots) * 3,
                        "animated_presenter_count": len(shots),
                        "rendered_layer_count": 0,
                        "music_sync_event_count": 3,
                        "presenter_music_sync_track_count": len(shots) * 23,
                        "presenter_bow_stroke_track_count": len(shots) * 3,
                        "presenter_finger_note_track_count": len(shots) * 12,
                        "presenter_body_balance_track_count": len(shots) * 2,
                        "presenter_weight_shift_track_count": len(shots) * 6,
                        "presenter_sync_timing_sources": [timing["source"]],
                    },
                    "final_video_qa": {
                        "status": "passed", "width": 720, "height": 1280,
                        "video_codec": "h264", "audio_sample_rate": 48000,
                        "fps": 25.0, "duration_seconds": 32.0,
                    },
                }

            engine = SimpleNamespace(W=720, H=1280, FPS=25, PACKAGE=package, OUT=output, WORK=work)
            timing = {
                "status": "analysed",
                "source": "decoded_audio_spectral_flux_autocorrelation",
                "duration_seconds": 24.0,
                "bpm": 120.0,
                "confidence": 0.91,
                "beat_times": [index * 0.5 for index in range(48)],
                "downbeats": [index * 2.0 for index in range(12)],
                "onsets": [0.2, 0.7, 1.2, 1.7],
                "note_events": [
                    {"time": 0.20, "note": 69, "velocity": 90, "duration_seconds": 0.24, "confidence": 0.92},
                    {"time": 0.70, "note": 72, "velocity": 88, "duration_seconds": 0.20, "confidence": 0.90},
                    {"time": 1.20, "note": 74, "velocity": 94, "duration_seconds": 0.22, "confidence": 0.91},
                    {"time": 1.70, "note": 76, "velocity": 91, "duration_seconds": 0.18, "confidence": 0.93},
                ],
                "note_analysis": {"source": "creator_uploaded_pcm_autocorrelation"},
            }
            plan = {
                "production_date": "2026-11-24",
                "slot_id": "real-performance",
                "title": "Creator violin performance",
                "topic": "A real recorded violin performance",
                "narration_script": "A verified performance story.",
            }
            result = render_procedural_daily_video(
                engine, plan,
                [{"source_id": "S1", "publisher_domain": "one.example"},
                 {"source_id": "S2", "publisher_domain": "two.example"}],
                audio, narration, {"subtitle_cues": [], "word_cues": []},
                beat_analysis=timing,
                director_generator=generate,
                render_function=render,
                rig_bundle_dir=rig,
            )
            actions = [
                shot["character_action"]
                for shot in captured["director"]["storyboard"]["shots"]
            ]
            self.assertTrue(actions)
            self.assertTrue(all(action["visible"] is True for action in actions))
            self.assertTrue(all(action["instrument_performance"] is True for action in actions))
            self.assertTrue(all(action["gesture"] == "violin_performance" for action in actions))
            self.assertTrue(all(len(action["music_sync"]["note_events"]) >= 4 for action in actions))
            self.assertTrue(all(
                action["music_sync"]["event_map_source"] == "creator_recording_pitch_analysis"
                for action in actions
            ))
            self.assertTrue(all(
                action["music_sync"]["duration_seconds"] == 32.0
                for action in actions
            ))
            self.assertGreaterEqual(result["music_sync_report"]["finger_note_event_count"], 4)
            self.assertEqual(result["music_sync_report"]["finger_note_sync_status"], "passed")
            presenter_sync = result["music_sync_report"]["presenter_motion_track_report"]
            self.assertEqual(
                presenter_sync["presenter_music_sync_track_count"], len(actions) * 23
            )
            self.assertEqual(
                presenter_sync["timing_source_verified"], timing["source"]
            )

    def test_daily_renderer_rejects_generated_picture_layers(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            rig = _build_approved_rig(root / "rig")
            package = root / "package"
            output = root / "output"
            work = root / "work"
            for folder in (package, output, work):
                folder.mkdir()
            audio, narration = root / "audio.wav", root / "voice.wav"
            audio.write_bytes(b"audio")
            narration.write_bytes(b"narration")
            authorization = {
                "mode": "approved_public_motion_graphics",
                "visual_provider": "local_vector",
                "illustration_approval_sha256": "c" * 64,
            }
            director = _valid_director_plan()
            director["presenter_mode"] = "motion_graphics_only"
            director["preview_only"] = False
            director["production_authorization"] = authorization
            for shot in director["storyboard"]["shots"]:
                shot["character_action"]["visible"] = False

            def generate(*args, **kwargs):
                return director

            def render(*args, **kwargs):
                return {
                    "status": "passed", "render_mode": "procedural_2d", "shot_count": 8,
                    "motion_report": {"status": "passed", "animated_stagecraft_scene_count": 8,
                                      "animated_stagecraft_object_count": 24, "animated_presenter_count": 0,
                                      "rendered_layer_count": 1},
                    "final_video_qa": {"status": "passed"},
                }
            engine = SimpleNamespace(W=720,H=1280,FPS=25,PACKAGE=package,OUT=output,WORK=work)
            with self.assertRaisesRegex(ProceduralDailyRenderError, "must not contain generated still-image layers"):
                render_procedural_daily_video(
                    engine,
                    {
                        "production_date":"2026-11-24",
                        "slot_id":"production-tech",
                        "title":"Title",
                        "topic":"Topic",
                        "narration_script":"Script",
                        "production_authorization": authorization,
                    },
                    [{"source_id":"1"},{"source_id":"2"}], audio,narration,{},
                    director_generator=generate,render_function=render,rig_bundle_dir=None,
                    beat_analysis={
                        "status": "metadata_verified",
                        "source": "declared_bpm_and_arrangement_event_map",
                        "duration_seconds": 24.0,
                        "bpm": 120.0,
                        "beat_times": [index * 0.5 for index in range(48)],
                        "onsets": [],
                    },
                )


if __name__ == "__main__":
    unittest.main()
