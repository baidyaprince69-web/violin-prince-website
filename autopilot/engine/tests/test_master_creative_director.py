"""Offline contract tests for the Master Creative Director."""
import json
import sys
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

from master_creative_director import (
    DirectorPlanError,
    build_director_request,
    normalize_director_plan,
    require_valid_director_plan,
    validate_director_plan,
)


def valid_director_plan():
    purposes = ["hook", "context", "reveal", "explanation", "contrast", "reveal", "payoff", "ending"]
    sizes = ["extreme_wide", "wide", "medium", "close_up", "macro", "overhead", "point_of_view", "close_up"]
    movements = ["dolly_in", "truck_left", "orbit", "pan", "crane_up", "tracking", "whip_pan", "dolly_out"]
    transitions = ["match_cut", "whip_pan", "dissolve", "cut", "foreground_wipe", "speed_ramp", "light_transition", "none"]
    shots = []
    for index in range(8):
        start = index * 4
        shots.append({
            "id": f"shot-{index + 1:02d}",
            "start_seconds": start,
            "end_seconds": start + 4,
            "purpose": purposes[index],
            "visual_subject": f"Distinct musical subject {index + 1}",
            "setting": f"Original visual environment {index + 1}",
            "visual_description": f"A unique cinematic visual moment showing subject detail {index + 1}",
            "composition": f"Layered composition with focal hierarchy {index + 1}",
            "camera": {
                "shot_size": sizes[index],
                "angle": f"Purposeful camera angle {index + 1}",
                "movement": movements[index],
                "focus": f"Focus follows visual detail {index + 1}",
            },
            "animation": {
                "subject_action": f"Subject performs a meaningful action {index + 1}",
                "environment_motion": f"Environment responds with a distinct movement {index + 1}",
                "graphic_action": "",
                "depth_motion": f"Foreground and background shift at different rates {index + 1}",
                "motion_rationale": f"Movement reveals the next part of the story {index + 1}",
            },
            "visual_layers": [
                {
                    "id": "background",
                    "role": "background",
                    "description": f"Full-frame environment without the subject {index + 1}",
                    "generation_prompt": f"Cinematic background plate, exclude subject, scene {index + 1}",
                    "z_index": 0,
                    "asset_mode": "opaque",
                    "motion": {
                        "type": "drift", "direction": "left", "intensity": 0.25,
                        "start_offset_seconds": 0,
                        "rationale": "Subtle environment drift adds depth."
                    }
                },
                {
                    "id": "subject",
                    "role": "subject",
                    "description": f"Isolated hero subject with transparent background {index + 1}",
                    "generation_prompt": f"Transparent cutout of the hero subject, scene {index + 1}",
                    "z_index": 20,
                    "asset_mode": "transparent_png",
                    "motion": {
                        "type": "float", "direction": "up", "intensity": 0.3,
                        "start_offset_seconds": 0.2,
                        "rationale": "A gentle subject movement gives the hero presence."
                    }
                },
                {
                    "id": "foreground",
                    "role": "foreground",
                    "description": f"Isolated foreground depth element {index + 1}",
                    "generation_prompt": f"Transparent foreground-only cinematic depth element, scene {index + 1}",
                    "z_index": 40,
                    "asset_mode": "transparent_png",
                    "motion": {
                        "type": "parallax", "direction": "right", "intensity": 0.45,
                        "start_offset_seconds": 0,
                        "rationale": "Independent foreground travel creates visual depth."
                    }
                }
            ],
            "transition_to_next": transitions[index],
            "narration_cue": f"Narration beat {index + 1}",
            "music_cue": f"Musical moment {index + 1}",
            "sound_effects": [],
        })
    return {
        "schema_version": 2,
        "story_understanding": {
            "central_truth": "A violin string transfers energy through the bridge into the instrument body.",
            "viewer_question": "How does a vibrating string become an audible sound?",
            "emotional_arc": ["curiosity", "discovery", "wonder"],
            "key_revelations": ["The bridge transfers vibration.", "The body moves air to create sound."],
        },
        "visual_concept": {
            "concept_name": "The Hidden Journey of Sound",
            "visual_metaphor": "A travelling energy pulse through a physical instrument.",
            "creative_rationale": "The metaphor makes an invisible mechanism visible without claiming literal footage.",
            "art_direction": "Tactile cinematic macro scenes and grounded technical visualisations.",
            "palette": {
                "dominant": "#24152E",
                "secondary": "#D45A4C",
                "accent": "#EACB8B",
                "harmony": "split_complementary",
                "reasoning": "The deep plum conveys mystery while warm coral suggests the energy being revealed.",
                "contrast_strategy": "Warm highlights are isolated against deep shadows; all captions use high-contrast backing.",
            },
            "lighting_plan": "Directional warm key light with cool controlled fill and atmospheric depth.",
            "composition_language": "Asymmetric framing, purposeful negative space, and foreground-to-background separation.",
        },
        "storyboard": {"duration_seconds": 32, "shots": shots},
        "edit_direction": {
            "pacing": "Begin with a rapid hook, breathe during the explanation, then accelerate into the payoff.",
            "transition_language": "Match the movement direction between related shots and use a whip pan only for the revelation.",
            "typography": "Large restrained editorial titles with word-level emphasis on key facts.",
            "sound_design": "Subtle tactile string, wood and air accents mixed beneath narration.",
            "music_mood": "Curious, intimate and progressively uplifting.",
            "music_sync_cues": [
                {"time_seconds": 2, "event": "First title reveal", "reason": "Land the hook on the opening accent."},
                {"time_seconds": 19, "event": "Energy transfer visual", "reason": "Align the key mechanism reveal with a musical pulse."},
                {"time_seconds": 29, "event": "Performance payoff", "reason": "Give the musical conclusion its own accent."},
            ],
            "final_payoff": "Resolve the energy journey into a short original violin phrase.",
        },
    }


class MasterCreativeDirectorTests(unittest.TestCase):
    def test_valid_shot_led_director_plan_passes(self):
        plan = valid_director_plan()
        self.assertEqual(validate_director_plan(plan), [])
        self.assertIs(require_valid_director_plan(plan), plan)

    def test_optional_supporting_character_scene_accepts_the_current_review_roles(self):
        plan = valid_director_plan()
        plan["storyboard"]["shots"][0]["supporting_character_scene"] = {
            "left_role": "educator",
            "right_role": "musician",
            "musician_action": "listening",
            "reason": "A quiet supporting pair gives the hook a second point of attention.",
        }
        self.assertEqual(validate_director_plan(plan), [])

        plan["storyboard"]["shots"][1]["supporting_character_scene"] = {
            "left_role": "teacher",
            "right_role": "musician",
            "musician_action": "violin_performance",
            "reason": "A teacher synonym must not bypass the current exact review-role contract.",
        }
        self.assertTrue(any(
            "left_role must be educator" in issue
            for issue in validate_director_plan(plan)
        ))

    def test_supporting_character_scene_is_optional_and_invalid_actions_are_rejected(self):
        plan = valid_director_plan()
        self.assertEqual(validate_director_plan(plan), [])
        plan["storyboard"]["shots"][0]["supporting_character_scene"] = {
            "left_role": "educator",
            "right_role": "musician",
            "musician_action": "dance",
            "reason": "Invalid musician action.",
        }
        self.assertTrue(any(
            "musician_action is unsupported" in issue
            for issue in validate_director_plan(plan)
        ))

    def test_minor_visual_metadata_errors_are_repaired_not_story_blockers(self):
        fixture = ENGINE / "tests" / "fixtures" / "master-director-procedural-demo.json"
        plan = json.loads(fixture.read_text(encoding="utf-8"))
        plan["visual_concept"]["palette"]["harmony"] = "warm cinematic look"
        plan["storyboard"]["shots"][0]["camera"]["movement"] = "slow cinematic drift"
        plan["storyboard"]["shots"][0]["procedural_scene"] = {
            "environment": "a glowing dreamy room",
            "objects": [],
        }
        plan["storyboard"]["shots"][1]["transition_to_next"] = "cinematic blur"
        plan["edit_direction"]["music_sync_cues"] = []
        for shot in plan["storyboard"]["shots"]:
            if isinstance(shot.get("character_action"), dict):
                shot["character_action"]["visible"] = False

        original_narration = plan.get("narration_script")
        normalized = normalize_director_plan(plan, story_context={
            "core_claim": "The verified lesson stays exactly as supplied.",
            "topic": "A violin acoustics lesson",
        })
        self.assertEqual(validate_director_plan(normalized), [])
        self.assertEqual(normalized.get("narration_script"), original_narration)
        self.assertEqual(normalized["visual_concept"]["palette"]["harmony"], "analogous")
        self.assertEqual(normalized["storyboard"]["shots"][0]["procedural_scene"]["environment"], "abstract")
        self.assertEqual(len(normalized["storyboard"]["shots"][0]["procedural_scene"]["objects"]), 2)
        self.assertIn(
            "violin",
            {item["kind"] for item in normalized["storyboard"]["shots"][0]["procedural_scene"]["objects"]},
        )
        self.assertTrue(any(shot["character_action"]["visible"] for shot in normalized["storyboard"]["shots"]))

    def test_normalizer_restores_violin_props_in_two_shots_for_graphics_only_explainers(self):
        fixture = ENGINE / "tests" / "fixtures" / "master-director-procedural-demo.json"
        plan = json.loads(fixture.read_text(encoding="utf-8"))
        plan["presenter_mode"] = "motion_graphics_only"
        plan["preview_only"] = True
        for shot in plan["storyboard"]["shots"]:
            shot["procedural_scene"]["objects"] = [
                item for item in shot["procedural_scene"]["objects"] if item["kind"] != "violin"
            ]

        normalized = normalize_director_plan(plan, story_context={
            "title": "How Digital Audio Captures Sound",
            "topic": "How digital audio captures sound",
            "core_claim": "Digital audio records sound as samples.",
        })
        shots = normalized["storyboard"]["shots"]
        violin_shot_indexes = [
            index for index, shot in enumerate(shots)
            if any(item["kind"] == "violin" for item in shot["procedural_scene"]["objects"])
        ]
        self.assertEqual(violin_shot_indexes, [0, len(shots) - 1])
        self.assertTrue(all(
            1 <= len(shot["procedural_scene"]["objects"]) <= 4
            for shot in shots
        ))
        self.assertTrue(all(
            not shot["character_action"]["visible"] for shot in shots
        ))
        self.assertEqual(validate_director_plan(normalized), [])

        for shot in shots:
            shot["procedural_scene"]["objects"] = [
                item for item in shot["procedural_scene"]["objects"] if item["kind"] != "violin"
            ]
        self.assertTrue(any(
            "at least two separate shots" in issue
            for issue in validate_director_plan(normalized)
        ))

    def test_procedural_demo_fixture_passes_without_image_layers(self):
        fixture = ENGINE / "tests" / "fixtures" / "master-director-procedural-demo.json"
        plan = json.loads(fixture.read_text(encoding="utf-8"))
        self.assertEqual(plan["render_mode"], "procedural_2d")
        self.assertEqual(validate_director_plan(plan), [])
        self.assertTrue(all("visual_layers" not in shot for shot in plan["storyboard"]["shots"]))
        self.assertTrue(all(len(shot["procedural_scene"]["objects"]) >= 2 for shot in plan["storyboard"]["shots"]))

    def test_two_shot_storyboard_is_rejected_but_three_shots_are_enough(self):
        plan = valid_director_plan()
        plan["storyboard"]["shots"] = plan["storyboard"]["shots"][:2]
        self.assertTrue(any("3 to 8" in item for item in validate_director_plan(plan)))

        plan = valid_director_plan()
        plan["storyboard"]["shots"] = plan["storyboard"]["shots"][:3]
        duration = plan["storyboard"]["duration_seconds"]
        segment = duration / 3
        for index, shot in enumerate(plan["storyboard"]["shots"]):
            shot["start_seconds"] = index * segment
            shot["end_seconds"] = (index + 1) * segment
            shot["transition_to_next"] = "cut" if index < 2 else "none"
        self.assertFalse(any("3 to 8" in item for item in validate_director_plan(plan)))

    def test_fixed_or_unreasoned_palette_is_rejected(self):
        plan = valid_director_plan()
        plan["visual_concept"]["palette"]["harmony"] = "blue and gold"
        plan["visual_concept"]["palette"]["reasoning"] = ""
        issues = validate_director_plan(plan)
        self.assertTrue(any("colour-theory" in item for item in issues))
        self.assertTrue(any("reasoning is required" in item for item in issues))

    def test_story_object_depth_plane_is_optional_but_validated(self):
        fixture = ENGINE / "tests" / "fixtures" / "master-director-procedural-demo.json"
        plan = json.loads(fixture.read_text(encoding="utf-8"))
        self.assertEqual(validate_director_plan(plan), [])
        plan["storyboard"]["shots"][0]["procedural_scene"]["objects"][0]["depth_plane"] = "foreground"
        self.assertEqual(validate_director_plan(plan), [])
        plan["storyboard"]["shots"][0]["procedural_scene"]["objects"][0]["depth_plane"] = "front-of-camera"
        self.assertTrue(any(
            "depth_plane must be background, midground or foreground" in item
            for item in validate_director_plan(plan)
        ))

    def test_camera_zoom_without_animated_scene_layer_is_rejected(self):
        plan = valid_director_plan()
        shot = plan["storyboard"]["shots"][0]
        shot["camera"]["movement"] = "zoom_in"
        shot["animation"] = {
            "subject_action": "",
            "environment_motion": "",
            "graphic_action": "",
            "depth_motion": "",
            "motion_rationale": "Only a camera push.",
        }
        self.assertTrue(any("camera zoom on a still image" in item for item in validate_director_plan(plan)))

    def test_timeline_gaps_are_rejected(self):
        plan = valid_director_plan()
        plan["storyboard"]["shots"][4]["start_seconds"] += 0.5
        self.assertTrue(any("gap or overlap" in item for item in validate_director_plan(plan)))

    def test_simple_cut_only_edit_is_allowed(self):
        plan = valid_director_plan()
        for shot in plan["storyboard"]["shots"][:-1]:
            shot["transition_to_next"] = "cut"
        self.assertEqual(validate_director_plan(plan), [])

    def test_missing_music_synchronization_is_rejected(self):
        plan = valid_director_plan()
        plan["edit_direction"]["music_sync_cues"] = []
        self.assertTrue(any("at least 1 time-coded event" in item for item in validate_director_plan(plan)))

    def test_request_keeps_preferences_optional_and_does_not_invent_them(self):
        request = build_director_request({
            "topic": "How a violin bridge transfers vibration",
            "title": "How Sound Travels Through a Violin",
            "narration_script": "A verified narration about the instrument.",
            "verified_sources": [{"url": "https://example.com/a"}, {"url": "https://example.org/b"}],
        })
        self.assertIn("colour theory", request["system"])
        self.assertIn("Do not blindly reuse a fixed", request["system"])
        self.assertIn("Never create a card, panel, glass surface, backing box", request["system"])
        self.assertIn("depth_plane to background, midground or foreground", request["system"])
        self.assertIn("Build 3 to 8 distinct, time-coded shots", request["system"])
        self.assertIn("prefer four purposeful shots", request["system"])
        self.assertIn("use six to eight only when the story has that many genuinely", request["system"])
        self.assertIn("Each shot needs 1–4 story-relevant objects", request["system"])
        self.assertIn("every Violin Prince educational short explainer", request["system"])
        self.assertIn("at least two", request["system"])
        self.assertIn("at least one time-coded synchronization event", request["system"])
        self.assertIn("graduated parallax rates", request["system"])
        self.assertIn("character_action.visible is a per-shot editorial decision", request["system"])
        self.assertIn("split_complementary", request["system"])
        self.assertIn("temperature_contrast", request["system"])
        self.assertIn("camera.movement: dolly_in, dolly_out, truck_left", request["system"])
        self.assertIn("camera.shot_size: extreme_wide, wide, medium", request["system"])
        self.assertIn("transition_to_next: cut, match_cut, whip_pan", request["system"])
        self.assertIn('shot must use the literal string "none".', request["system"])
        self.assertIn('"creator_preferences":{}', request["user"])


    def test_scheduled_director_request_marks_public_rendering_scope(self):
        request = build_director_request({
            "topic": "How a violin bridge transfers vibration",
            "title": "How Sound Travels Through a Violin",
            "narration_script": "A verified narration about the instrument.",
            "verified_sources": [{"url": "https://example.com/a"}, {"url": "https://example.org/b"}],
            "rendering_intent": "scheduled_public_production",
        })
        payload_text = request["user"].split("\n\n", 1)[-1]
        payload = json.loads(payload_text)
        self.assertEqual(
            payload["story_context"]["rendering_intent"],
            "scheduled_public_production",
        )
        self.assertIn("omit supporting_character_scene entirely", request["user"])
        self.assertIn("Only include that optional field for an explicitly requested unpublished preview", request["user"])

    def test_evergreen_director_accepts_one_verified_authoritative_source(self):
        request = build_director_request({
            "topic": "How the violin soundpost transfers vibration",
            "title": "The Violin's Hidden Soundpost",
            "narration_script": "A verified four-sentence evergreen lesson.",
            "verified_sources": [{
                "source_id": "S001",
                "publisher_domain": "phys.unsw.edu.au",
                "evidence_text": "A verified authoritative university reference about violin soundpost vibration.",
            }],
            "evidence_mode": "evergreen_reference",
            "content_origin": "ai_original_evergreen_explainer",
        })
        self.assertIn('"evidence_mode":"evergreen_reference"', request["user"])
        self.assertIn('"content_origin":"ai_original_evergreen_explainer"', request["user"])
        self.assertIn('"source_id":"S001"', request["user"])

    def test_director_does_not_apply_evergreen_single_source_rule_to_current_news(self):
        with self.assertRaisesRegex(DirectorPlanError, "at least two verified source records"):
            build_director_request({
                "topic": "A current music technology announcement",
                "title": "A current production technology update",
                "narration_script": "A verified current-news narration.",
                "verified_sources": [{"source_id": "S001", "publisher_domain": "publisher.example"}],
                "evidence_mode": "news",
                "content_origin": "source_verified_current_story",
            })

    def test_director_rejects_incomplete_evergreen_mode_markers(self):
        with self.assertRaisesRegex(DirectorPlanError, "requires both evidence_mode"):
            build_director_request({
                "topic": "How the violin soundpost transfers vibration",
                "title": "The Violin's Hidden Soundpost",
                "narration_script": "A verified evergreen narration.",
                "verified_sources": [{"source_id": "S001"}],
                "evidence_mode": "evergreen_reference",
                "content_origin": "source_verified_current_story",
            })

    def test_request_accepts_curated_deterministic_evergreen_reference(self):
        request = build_director_request({
            "topic": "How melodic contour gives a melody its shape",
            "title": "The Shape Hidden Inside a Melody",
            "hook": "Why can two melodies have different shapes?",
            "narration_script": (
                "Why can two melodies have different shapes? "
                "Melodic contour describes the shape created by changing pitches. "
                "A melody's pitches may rise or fall as the notes progress. "
                "Listeners can describe that shape with simple words."
            ),
            "verified_sources": [{
                "source_id": "LIBRETEXTS_MELODY",
                "publisher_domain": "human.libretexts.org",
                "url": "https://human.libretexts.org/Bookshelves/Music/Music_Theory/Understanding_Basic_Music_Theory_(Schmidt-Jones)/04%3A_Defintions/4.03%3A_Melody",
            }],
            "evidence_mode": "evergreen_reference",
            "content_origin": "curated_deterministic_evergreen_explainer",
            "core_claim": "Melodic contour describes the recognizable shape created by the rise and fall of pitches in a melody.",
        })
        self.assertIn('"content_origin":"curated_deterministic_evergreen_explainer"', request["user"])

    def test_music_video_request_uses_measured_audio_without_requiring_narration_or_sources(self):
        request = build_director_request(
            {
                "topic": "A quiet journey from longing to release",
                "title": "Midnight Resonance",
                "creative_brief": "A cinematic violin interpretation of the song's emotional arc.",
                "audio_timing": {
                    "duration_seconds": 120.0,
                    "bpm": 96.0,
                    "confidence": 0.92,
                    "beat_times": [0.0, 0.625, 1.25, 119.375],
                    "downbeats": [0.0, 2.5, 5.0, 117.5],
                },
            },
            production_format="music_video",
        )
        self.assertIn("complete original full-length MUSIC VIDEO", request["system"])
        self.assertIn("Build 8 to 80 distinct, time-coded shots across the complete measured song", request["system"])
        self.assertNotIn("prefer four purposeful shots", request["system"])
        self.assertIn("frozen source artwork", request["system"])
        self.assertIn("graduated parallax", request["system"])
        self.assertIn("non-narrated", request["system"])
        self.assertIn('"duration_seconds":120.0', request["user"])
        self.assertIn('"production_format":"music_video"', request["user"])
        self.assertNotIn("verified_sources", request["user"])

    def test_music_video_request_rejects_unmeasured_timing(self):
        with self.assertRaisesRegex(DirectorPlanError, "two measured beat times"):
            build_director_request(
                {
                    "topic": "An emotional musical journey",
                    "title": "Midnight Resonance",
                    "audio_timing": {
                        "duration_seconds": 120.0,
                        "bpm": 96.0,
                        "confidence": 0.9,
                        "beat_times": [0.0],
                    },
                },
                production_format="music_video",
            )

    def test_music_video_contract_accepts_full_track_timeline_and_empty_narration(self):
        fixture = ENGINE / "tests" / "fixtures" / "master-director-procedural-demo.json"
        plan = json.loads(fixture.read_text(encoding="utf-8"))
        plan["production_format"] = "music_video"
        plan["music_video_director_version"] = "violin-prince-music-video-director-v1"
        plan["storyboard"]["duration_seconds"] = 90.0
        shot_duration = 90.0 / len(plan["storyboard"]["shots"])
        for index, shot in enumerate(plan["storyboard"]["shots"]):
            shot["start_seconds"] = round(index * shot_duration, 4)
            shot["end_seconds"] = round((index + 1) * shot_duration, 4)
            shot["narration_cue"] = ""
        self.assertEqual(validate_director_plan(plan), [])

    def test_request_requires_verified_sources(self):
        with self.assertRaises(DirectorPlanError):
            build_director_request({
                "topic": "A story",
                "title": "A title",
                "narration_script": "A narration",
                "verified_sources": [],
            })


if __name__ == "__main__":
    unittest.main()
