"""End-to-end mapping tests for procedural Master Director v3 plans."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ENGINE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_DIR))

from procedural_director_renderer import ProceduralDirectorError, build_procedural_director_project
from master_creative_director import normalize_director_plan, validate_director_plan


FIXTURE = ENGINE_DIR / "tests" / "fixtures" / "master-director-procedural-demo.json"
RIG_BUNDLE = ENGINE_DIR / "assets" / "characters" / "violin-prince-rig"


class ProceduralDirectorRendererTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.image_stager = patch(
            "procedural_director_renderer.stage_mint_cc0_image",
            side_effect=self._stage_test_image,
        )
        self.image_stager.start()
        self.plate_stager = patch(
            "procedural_director_renderer.render_local_vector_scene",
            side_effect=self._render_test_plate,
        )
        self.plate_stager.start()

    def tearDown(self):
        self.image_stager.stop()
        self.plate_stager.stop()

    @staticmethod
    def _stage_test_image(source, project_dir):
        root = Path(project_dir)
        relative = Path("assets/visual-instruments/mint-cc0") / source["filename"]
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        image = Image.new("RGBA", (1200, 1200), (0, 0, 0, 0))
        image.putpixel((600, 600), (230, 180, 120, 255))
        image.save(target, format="PNG")
        return {
            "relative_path": relative.as_posix(),
            "absolute_path": target,
            "sha256": source["sha256"],
            "width": 1200,
            "height": 1200,
            "bytes": target.stat().st_size,
            "alpha": True,
        }


    @staticmethod
    def _render_test_plate(scene, index, plan, output_path, *, transparent_background=False):
        if transparent_background is not True:
            raise AssertionError("Catalogued vector plates must use transparent output.")
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        image = Image.new("RGBA", (1024, 1792), (0, 0, 0, 0))
        image.putpixel((512, 896), (230, 180, 120, 255))
        image.save(target, format="PNG")
        return target

    def test_source_grounded_procedural_plan_passes_v3_contract(self):
        self.assertEqual(validate_director_plan(self.plan), [])
        self.assertEqual(self.plan["render_mode"], "procedural_2d")
        self.assertEqual(len(self.plan["storyboard"]["shots"]), 8)
        self.assertTrue(all(shot["procedural_scene"]["objects"] for shot in self.plan["storyboard"]["shots"]))

    def test_director_shots_become_motion_scenes_with_catalogue_image_layers(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = build_procedural_director_project(
                self.plan,
                temporary,
                rig_bundle_dir=RIG_BUNDLE,
            )
            root = Path(temporary)
            self.assertEqual(project["render_mode"], "procedural_2d")
            self.assertEqual(project["duration_seconds"], 32)
            self.assertEqual(len(project["scenes"]), 8)
            self.assertEqual(project["visual_asset_policy"]["generated_scene_images"], 0)
            self.assertEqual(project["visual_asset_policy"]["generated_cutout_images"], 0)
            self.assertGreater(len(project["shot_asset_manifest"]), 0)
            self.assertGreater(len(project["vector_plate_manifest"]), 0)
            self.assertEqual(
                project["visual_asset_policy"]["catalog_image_layers"],
                len(project["shot_asset_manifest"]) + len(project["vector_plate_manifest"]),
            )
            self.assertEqual(
                project["visual_asset_policy"]["local_vector_plate_layers"],
                len(project["vector_plate_manifest"]),
            )
            self.assertTrue(any(item["status"] == "staged" for item in project["visual_asset_selections"]))

            character = next(item for item in project["characters"] if item["id"] == "violin-prince")
            self.assertEqual(len(character["layers"]), 9)
            for section in ("layers",):
                for item in character.get(section, []):
                    asset = (root / item["src"]).resolve()
                    self.assertTrue(asset.is_file(), item["src"])
                    self.assertIn("assets/characters/violin-prince/", item["src"])
            for section in ("expressions", "pose_assets"):
                for item in (character.get(section) or {}).values():
                    self.assertTrue((root / item["src"]).is_file(), item["src"])

            for source_shot, scene in zip(self.plan["storyboard"]["shots"], project["scenes"], strict=True):
                with self.subTest(scene=scene["id"]):
                    self.assertEqual(scene["id"], source_shot["id"])
                    self.assertEqual(scene["visual_mode"], "procedural_2d")
                    self.assertEqual(scene["stagecraft"]["environment"], source_shot["procedural_scene"]["environment"])
                    original_objects = source_shot["procedural_scene"]["objects"]
                    self.assertEqual(scene["stagecraft"]["objects"][:len(original_objects)], original_objects)
                    catalog_objects = scene["stagecraft"]["objects"][len(original_objects):]
                    for catalog_object in catalog_objects:
                        self.assertTrue(catalog_object["id"].startswith("catalog-"))
                        self.assertGreaterEqual(catalog_object["x"], 0.015)
                        self.assertLessEqual(catalog_object["x"], 0.985)
                    self.assertIsInstance(scene["stagecraft"]["image_assets"], list)
                    for image_asset in scene["stagecraft"]["image_assets"]:
                        if (
                            "visual-instruments/mint-cc0/" in image_asset["image_src"]
                            and source_shot["character_action"].get("visible") is True
                        ):
                            self.assertEqual(image_asset["depth_plane"], "midground")
                        image_path = root / image_asset["image_src"]
                        self.assertTrue(image_path.is_file(), image_asset["image_src"])
                        if "visual-plates/local-vector/" in image_asset["image_src"]:
                            with Image.open(image_path) as plate:
                                self.assertEqual(plate.mode, "RGBA")
                                self.assertEqual(plate.getchannel("A").getextrema()[0], 0)
                    self.assertEqual(scene["director_camera"], source_shot["camera"])
                    expected_action = dict(source_shot["character_action"])
                    if source_shot.get("graphic_data"):
                        expected_action.update({"x": 315, "scale": 0.56})
                    self.assertEqual(scene["character_actions"]["violin-prince"], expected_action)
                    self.assertNotIn("visual_layers", scene)
                    self.assertNotIn("image", scene)
                    self.assertEqual(scene.get("graphic_data"), source_shot.get("graphic_data"))
                    if source_shot.get("graphic_data"):
                        self.assertEqual(scene["visual_composition"]["layout"], "graphic_left_presenter_right")
                        self.assertEqual(scene["character_actions"]["violin-prince"]["x"], 315)
                        self.assertEqual(scene["character_actions"]["violin-prince"]["scale"], 0.56)
                    else:
                        self.assertNotIn("visual_composition", scene)
                    self.assertGreater(scene["duration"], 0)
                    self.assertTrue(scene["animation_execution_status"].startswith("procedural_"))

            saved = json.loads((root / "project.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["director_contract"], "violin-prince-master-director-v3")
            self.assertEqual(saved["diagnostics"]["publishing"], "disabled")

    def test_soundpost_and_bass_bar_shot_stages_the_internal_anatomy_plate(self):
        import copy

        plan = copy.deepcopy(self.plan)
        shot = plan["storyboard"]["shots"][0]
        shot["visual_subject"] = "How the violin soundpost and bass bar work"
        shot["narration_cue"] = (
            "The bass bar runs lengthwise beneath the G-side bridge foot. "
            "The soundpost stands between the top and back plates, just behind the E-side foot."
        )
        shot["visual_description"] = (
            "An interior violin anatomy view, showing the lengthwise bass bar and separate "
            "soundpost between the top and back plates."
        )
        shot["setting"] = "A carefully lit, warm schematic of the violin's internal support."
        shot["composition"] = "Internal plate layout above a simplified transverse section."
        shot["required_visual_concepts"] = ["soundpost", "bass-bar"]
        shot["catalog_image_depth_plane"] = "foreground"

        with tempfile.TemporaryDirectory() as temporary:
            project = build_procedural_director_project(
                plan,
                temporary,
                rig_bundle_dir=RIG_BUNDLE,
            )
            selected = project["visual_asset_selections"][0]
            self.assertIn("plate.violin.internal-anatomy", selected["selected_asset_ids"])
            self.assertEqual(selected["staged_vector_plate_id"], "plate.violin.internal-anatomy")
            self.assertEqual(selected["vector_plate_status"], "staged")
            manifest = next(
                item for item in project["vector_plate_manifest"]
                if item["asset_id"] == "plate.violin.internal-anatomy"
            )
            image_path = Path(temporary) / manifest["relative_path"]
            self.assertTrue(image_path.is_file())
            with Image.open(image_path) as image:
                self.assertEqual(image.mode, "RGBA")
                self.assertEqual(image.size, (1024, 1792))
                self.assertEqual(image.getchannel("A").getextrema()[0], 0)
            anatomy_image = next(
                item for item in project["scenes"][0]["stagecraft"]["image_assets"]
                if item.get("image_src") == manifest["relative_path"]
            )
            self.assertEqual(anatomy_image["depth_plane"], "foreground")

    def test_soundpost_cutaway_shot_stages_the_dedicated_cutaway_plate(self):
        import copy

        plan = copy.deepcopy(self.plan)
        shot = plan["storyboard"]["shots"][0]
        shot["visual_subject"] = "A violin soundpost cutaway"
        shot["narration_cue"] = (
            "The soundpost sits between the top and back plates, just behind the E-side bridge foot."
        )
        shot["visual_description"] = (
            "A clearly labelled internal cutaway showing the soundpost behind the treble foot "
            "and the bass bar beneath the bass-side bridge foot."
        )
        shot["setting"] = "A clean technical violin cutaway."
        shot["composition"] = "Internal plan and bridge-line cross-section."
        shot["required_visual_concepts"] = ["soundpost-cutaway"]
        shot["catalog_image_depth_plane"] = "foreground"

        with tempfile.TemporaryDirectory() as temporary:
            project = build_procedural_director_project(
                plan,
                temporary,
                rig_bundle_dir=RIG_BUNDLE,
            )
            selected = project["visual_asset_selections"][0]
            self.assertIn("plate.violin.internal-cutaway", selected["selected_asset_ids"])
            self.assertEqual(selected["staged_vector_plate_id"], "plate.violin.internal-cutaway")
            self.assertEqual(selected["vector_plate_status"], "staged")
            manifest = next(
                item for item in project["vector_plate_manifest"]
                if item["asset_id"] == "plate.violin.internal-cutaway"
            )
            self.assertEqual(manifest["visual_mode"], "violin_internal_cutaway")
            image_path = Path(temporary) / manifest["relative_path"]
            self.assertTrue(image_path.is_file())
            with Image.open(image_path) as image:
                self.assertEqual(image.mode, "RGBA")
                self.assertEqual(image.size, (1024, 1792))
                self.assertEqual(image.getchannel("A").getextrema()[0], 0)
            cutaway_image = next(
                item for item in project["scenes"][0]["stagecraft"]["image_assets"]
                if item.get("image_src") == manifest["relative_path"]
            )
            self.assertEqual(cutaway_image["size"], 68)
            self.assertEqual(cutaway_image["depth_plane"], "foreground")

    def test_contextual_supporting_character_is_placed_from_character_library(self):
        import copy

        plan = copy.deepcopy(self.plan)
        shot = plan["storyboard"]["shots"][0]
        shot["visual_subject"] = "A scientist investigates how sound moves"
        shot["narration_cue"] = "A scientist studies the way sound travels through the room."
        shot["visual_description"] = "A stylized scientist observes a sound-wave experiment."
        shot["setting"] = "A quiet research laboratory."
        shot["composition"] = "A supporting scientist stands in clear side space beside the presenter."
        shot["required_visual_concepts"] = ["scientist"]
        shot["character_action"]["visible"] = True

        with tempfile.TemporaryDirectory() as temporary:
            project = build_procedural_director_project(
                plan,
                temporary,
                rig_bundle_dir=RIG_BUNDLE,
            )
        scientist = next(
            item for item in project["catalog_character_manifest"]
            if item["asset_id"] == "character.scientist"
        )
        self.assertEqual(scientist["renderer_kind"], "scientist")
        scene = project["scenes"][0]
        staged_character = next(
            item for item in scene["stagecraft"]["objects"]
            if item["kind"] == "scientist"
        )
        self.assertEqual(staged_character["depth_plane"], "midground")
        self.assertTrue(
            staged_character["x"] < 0.235 or staged_character["x"] > 0.765,
            "supporting character must use a side safe area clear of the presenter",
        )
        selection = scene["visual_asset_selection"]
        self.assertIn("character.scientist", selection["supporting_character_ids"])
        self.assertTrue(selection["smart_placement"]["collision_free"])

    def test_two_contextual_supporting_characters_are_placed_without_collisions(self):
        import copy

        plan = copy.deepcopy(self.plan)
        shot = plan["storyboard"]["shots"][0]
        shot["visual_subject"] = "A scientist and educator explore sound waves together"
        shot["narration_cue"] = (
            "A scientist and an educator demonstrate how sound waves travel through a room."
        )
        shot["visual_description"] = (
            "A scientist and educator collaborate on a sound-wave experiment."
        )
        shot["setting"] = "A combined research laboratory and classroom."
        shot["composition"] = (
            "The presenter remains central while both supporting characters occupy separate side spaces."
        )
        shot["required_visual_concepts"] = ["scientist", "educator"]
        shot["max_supporting_characters"] = 2
        shot["character_action"]["visible"] = True

        with tempfile.TemporaryDirectory() as temporary:
            project = build_procedural_director_project(
                plan,
                temporary,
                rig_bundle_dir=RIG_BUNDLE,
            )

        scene = project["scenes"][0]
        selection = scene["visual_asset_selection"]
        expected_ids = ["character.scientist", "character.educator"]
        self.assertCountEqual(selection["supporting_character_ids"], expected_ids)

        cast = [
            item for item in scene["stagecraft"]["objects"]
            if item.get("kind") in {"scientist", "educator"}
        ]
        self.assertCountEqual([item["kind"] for item in cast], ["scientist", "educator"])
        for item in cast:
            self.assertTrue(
                item["x"] < 0.235 or item["x"] > 0.765,
                "supporting characters must remain outside the presenter's reserved region",
            )

        for index, first in enumerate(cast):
            for second in cast[index + 1:]:
                horizontal_overlap = abs(first["x"] - second["x"]) < (
                    first["size"] + second["size"]
                ) / 720 + 0.012
                vertical_overlap = abs(first["y"] - second["y"]) < (
                    first["size"] + second["size"]
                ) / 1280 + 0.012
                self.assertFalse(
                    horizontal_overlap and vertical_overlap,
                    "supporting characters must not overlap each other",
                )

        self.assertTrue(selection["smart_placement"]["collision_free"])
        character_statuses = {
            item["asset_id"]: item["status"]
            for item in selection["staged_object_ids"]
            if item.get("asset_id") in expected_ids
        }
        self.assertEqual(
            character_statuses,
            {asset_id: "placed" for asset_id in expected_ids},
        )

    def test_graphics_only_project_stages_no_character_rig(self):
        self.plan["presenter_mode"] = "motion_graphics_only"
        self.plan["preview_only"] = True
        self.plan = normalize_director_plan(self.plan)
        with tempfile.TemporaryDirectory() as temporary:
            project = build_procedural_director_project(
                self.plan,
                temporary,
                rig_bundle_dir=None,
            )
        self.assertEqual(project["characters"], [])
        self.assertIn(
            project["visual_asset_policy"]["mode"],
            {"procedural_vectors_only", "procedural_vectors_and_catalog_images_only"},
        )
        self.assertEqual(
            project["visual_asset_policy"]["catalog_image_layers"],
            len(project["shot_asset_manifest"]) + len(project["vector_plate_manifest"]),
        )
        self.assertEqual(project["diagnostics"]["rig_scope"], "none_motion_graphics_only")
        self.assertTrue(project["diagnostics"]["preview_only"])
        self.assertTrue(all(scene["character_actions"] == {} for scene in project["scenes"]))

    def test_strict_story_visual_requirement_stages_only_the_matching_local_plate(self):
        import copy

        plan = copy.deepcopy(self.plan)
        plan["presenter_mode"] = "motion_graphics_only"
        plan["preview_only"] = True
        for scene_shot in plan["storyboard"]["shots"]:
            action = scene_shot.get("character_action")
            if isinstance(action, dict):
                action["visible"] = False
        shot = plan["storyboard"]["shots"][0]
        shot["strict_visual_requirements"] = True
        shot["required_visual_concepts"] = ["vibrato-fingerboard"]
        shot["required_vector_mode"] = "vibrato_fingerboard"
        shot["preferred_visual_libraries"] = ["musical-instruments", "technical-visuals"]

        with tempfile.TemporaryDirectory() as temporary:
            project = build_procedural_director_project(
                plan,
                temporary,
                rig_bundle_dir=None,
            )

        selection = project["visual_asset_selections"][0]
        self.assertTrue(selection["strict_visual_requirements"])
        self.assertEqual(
            selection["selected_asset_ids"],
            ["plate.violin.vibrato-fingerboard"],
        )
        self.assertEqual(
            selection["staged_vector_plate_id"],
            "plate.violin.vibrato-fingerboard",
        )
        self.assertEqual(selection["asset_gaps"], [])
        self.assertEqual(selection["vector_plate_status"], "staged")
        self.assertEqual(project["vector_plate_manifest"][0]["visual_mode"], "vibrato_fingerboard")

    def test_strict_story_visual_requirement_fails_when_its_plate_is_missing(self):
        import copy

        plan = copy.deepcopy(self.plan)
        plan["presenter_mode"] = "motion_graphics_only"
        plan["preview_only"] = True
        for scene_shot in plan["storyboard"]["shots"]:
            action = scene_shot.get("character_action")
            if isinstance(action, dict):
                action["visible"] = False
        shot = plan["storyboard"]["shots"][0]
        shot["strict_visual_requirements"] = True
        shot["required_visual_concepts"] = ["not-in-the-approved-catalog"]
        shot["required_vector_mode"] = "vibrato_fingerboard"
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ProceduralDirectorError, "no exact, approved local visual plate"):
                build_procedural_director_project(
                    plan,
                    temporary,
                    rig_bundle_dir=None,
                )

    def test_full_body_bundle_assets_are_preserved_in_master_director_project(self):
        import shutil

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = root / "full-body-bundle"
            shutil.copytree(RIG_BUNDLE, bundle)
            spec_path = bundle / "character.json"
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
            image_name = "expression-neutral.png"
            self.assertTrue((bundle / image_name).is_file())

            spec["layers"].extend([
                {
                    "id": role, "role": role, "src": image_name,
                    "x": 80, "y": 420, "width": 40, "height": 60,
                    "pivot_x": 0.5, "pivot_y": 0.5, "z_index": 30 + index,
                }
                for index, role in enumerate((
                    "left_thigh", "left_calf", "left_foot",
                    "right_thigh", "right_calf", "right_foot",
                ))
            ])
            for index, joint in enumerate((
                "left_hip", "left_knee", "left_ankle",
                "right_hip", "right_knee", "right_ankle",
            )):
                spec["joints"][joint] = {
                    "x": 0.25 + (index % 3) * 0.2,
                    "y": 0.58 + (index // 3) * 0.12,
                }
            spec["base_art"] = {
                "src": image_name, "x": 0, "y": 0, "width": 441, "height": 755,
            }
            spec["performance"] = {
                "schema": "violin-prince-fullbody-performance-v3",
                "instrument_performance": True,
            }
            spec["props"] = {
                "violin": {
                    "id": "violin", "src": image_name, "x": 160, "y": 120,
                    "width": 120, "height": 48, "pivot_x": 0.22, "pivot_y": 0.5,
                    "z_index": 25, "attach_to": "torso",
                },
                "bow": {
                    "id": "bow", "src": image_name, "x": 170, "y": 30,
                    "width": 120, "height": 12, "pivot_x": 0.04, "pivot_y": 0.96,
                    "z_index": 35, "attach_to": "left_hand",
                },
            }
            spec["head_variants"] = {
                "focused": {
                    "src": image_name, "x": 120, "y": 20, "width": 80, "height": 100,
                    "pivot_x": 0.5, "pivot_y": 0.92,
                }
            }
            spec["head_angles"] = {
                "front": {
                    "src": image_name, "x": 120, "y": 20, "width": 80, "height": 100,
                    "pivot_x": 0.5, "pivot_y": 0.92,
                }
            }
            spec_path.write_text(json.dumps(spec), encoding="utf-8")

            project_root = root / "director-project"
            project = build_procedural_director_project(
                self.plan,
                project_root,
                rig_bundle_dir=bundle,
            )
            character = project["characters"][0]
            self.assertEqual(
                project["diagnostics"]["rig_scope"],
                "full_body_violin_performance",
            )
            self.assertEqual(
                set(project["diagnostics"]["attached_instrument_props"]),
                {"violin", "bow"},
            )
            self.assertEqual(set(character["props"]), {"violin", "bow"})
            for item in character["props"].values():
                self.assertTrue((project_root / item["src"]).is_file(), item["src"])
            self.assertTrue((project_root / character["base_art"]["src"]).is_file())
            for section in ("head_variants", "head_angles"):
                for item in character[section].values():
                    self.assertTrue((project_root / item["src"]).is_file(), item["src"])
            self.assertEqual(
                character["performance"]["schema"],
                "violin-prince-fullbody-performance-v3",
            )
            readme = (project_root / "README.txt").read_text(encoding="utf-8")
            self.assertIn("leg joints", readme)
            self.assertIn("violin/bow props", readme)

    def test_supporting_3d_characters_require_an_explicit_unpublished_preview(self):
        import copy

        plan = copy.deepcopy(self.plan)
        plan["storyboard"]["shots"][0]["supporting_character_scene"] = {
            "left_role": "educator",
            "right_role": "musician",
            "musician_action": "listening",
            "reason": "An educator and musician make the explanation easier to follow.",
        }
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(
                ProceduralDirectorError,
                "explicit unpublished Director preview route",
            ):
                build_procedural_director_project(
                    plan, temporary, rig_bundle_dir=RIG_BUNDLE
                )
            self.assertFalse((Path(temporary) / "project.json").exists())

        with tempfile.TemporaryDirectory() as temporary:
            project = build_procedural_director_project(
                plan, temporary, rig_bundle_dir=RIG_BUNDLE,
                allow_review_candidates=True,
            )
        scene = project["scenes"][0]
        self.assertEqual(scene["three_d_characters"]["purpose"], "review")
        self.assertEqual(scene["three_d_characters"]["left_role"], "educator")
        self.assertEqual(scene["three_d_characters"]["right_role"], "musician")
        self.assertFalse(scene["three_d_characters"]["performance_demo"])
        self.assertEqual(project["diagnostics"]["three_d_character_review_scene_count"], 1)

    def test_3d_violinist_uses_creator_pitch_events_sliced_to_the_shot(self):
        import copy

        plan = copy.deepcopy(self.plan)
        shot = plan["storyboard"]["shots"][0]
        shot["supporting_character_scene"] = {
            "left_role": "educator",
            "right_role": "musician",
            "musician_action": "violin_performance",
            "reason": "The educator introduces a real phrase played by the supporting violinist.",
        }
        shot["character_action"]["music_sync"] = {
            "source": "creator_uploaded_pcm_autocorrelation",
            "event_map_source": "creator_recording_pitch_analysis",
            "duration_seconds": 32.0,
            "confidence": 0.91,
            "bpm": 120.0,
            "beat_times": [i * 0.5 for i in range(64)],
            "downbeats": [i * 2.0 for i in range(16)],
            "note_events": [
                {"time": t, "note": note, "velocity": 90, "duration_seconds": 0.3}
                for t, note in ((0.2, 69), (0.7, 72), (1.2, 74), (1.7, 76), (2.2, 77), (2.7, 79), (3.2, 81), (3.7, 79))
            ],
        }
        with tempfile.TemporaryDirectory() as temporary:
            project = build_procedural_director_project(
                plan, temporary, rig_bundle_dir=RIG_BUNDLE,
                allow_review_candidates=True,
            )
        scene = project["scenes"][0]
        request = scene["three_d_characters"]
        timeline = request["performance_timeline"]
        self.assertEqual(request["purpose"], "review")
        self.assertTrue(request["performance_demo"])
        self.assertEqual(timeline["event_map_source"], "creator_recording_pitch_analysis")
        self.assertEqual(timeline["source"], "creator_uploaded_pcm_autocorrelation")
        self.assertEqual(timeline["duration_seconds"], scene["duration"])
        self.assertEqual([item["time"] for item in timeline["note_events"]], [0.2, 0.7, 1.2, 1.7, 2.2, 2.7, 3.2, 3.7])
        self.assertEqual(timeline["beat_times"][:4], [0.0, 0.5, 1.0, 1.5])
        self.assertEqual(project["diagnostics"]["three_d_character_performance_scene_count"], 1)

    def test_3d_violinist_refuses_sampled_midi_or_low_confidence_source_maps(self):
        import copy

        for override, expected in (
            ({"event_map_source": "sampled_midi"}, "creator-recording"),
            ({"confidence": 0.12}, "confidence"),
        ):
            plan = copy.deepcopy(self.plan)
            shot = plan["storyboard"]["shots"][0]
            shot["supporting_character_scene"] = {
                "left_role": "educator",
                "right_role": "musician",
                "musician_action": "violin_performance",
                "reason": "This test verifies the creator-recording event gate.",
            }
            sync = {
                "source": "creator_uploaded_pcm_autocorrelation",
                "event_map_source": "creator_recording_pitch_analysis",
                "duration_seconds": 32.0,
                "confidence": 0.91,
                "bpm": 120.0,
                "beat_times": [i * 0.5 for i in range(64)],
                "downbeats": [i * 2.0 for i in range(16)],
                "note_events": [
                    {"time": t, "note": note, "velocity": 90, "duration_seconds": 0.3}
                    for t, note in ((0.2, 69), (0.7, 72), (1.2, 74), (1.7, 76))
                ],
            }
            sync.update(override)
            shot["character_action"]["music_sync"] = sync
            with tempfile.TemporaryDirectory() as temporary:
                with self.subTest(override=override), self.assertRaisesRegex(
                    ProceduralDirectorError, expected
                ):
                    build_procedural_director_project(
                        plan, temporary, rig_bundle_dir=RIG_BUNDLE,
                        allow_review_candidates=True,
                    )

    def test_narration_word_cues_are_attached_to_visible_presenter_actions(self):
        narration_info = {
            "timing_source": "verified_test_word_alignment",
            "word_cues": [
                {"text": "The", "start": 0.12, "end": 0.24},
                {"text": "violin", "start": 0.31, "end": 0.62},
            ],
        }
        with tempfile.TemporaryDirectory() as temporary:
            project = build_procedural_director_project(
                self.plan,
                temporary,
                rig_bundle_dir=RIG_BUNDLE,
                narration_info=narration_info,
            )
        visible_scenes = [
            scene for scene in project["scenes"]
            if scene["character_actions"].get("violin-prince", {}).get("visible") is True
        ]
        self.assertTrue(visible_scenes)
        action = visible_scenes[0]["character_actions"]["violin-prince"]
        self.assertEqual(action["speech_word_cues"], narration_info["word_cues"])
        self.assertEqual(action["speech_timing_source"], "verified_test_word_alignment")
        self.assertEqual(
            project["diagnostics"]["speech_sync"]["status"],
            "word_timing_attached",
        )
        self.assertEqual(project["diagnostics"]["speech_sync"]["word_timing_count"], 2)

    def test_invalid_procedural_scene_is_rejected_before_project_creation(self):
        bad = json.loads(json.dumps(self.plan))
        bad["storyboard"]["shots"][0]["procedural_scene"]["objects"][0]["kind"] = "background_jpeg"
        self.assertTrue(any("kind is unsupported" in issue for issue in validate_director_plan(bad)))
        bad_depth = json.loads(json.dumps(self.plan))
        bad_depth["storyboard"]["shots"][0]["catalog_image_depth_plane"] = "under-character"
        self.assertTrue(any(
            "catalog_image_depth_plane must be background, midground or foreground" in issue
            for issue in validate_director_plan(bad_depth)
        ))
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(ProceduralDirectorError):
                build_procedural_director_project(bad, temporary, rig_bundle_dir=RIG_BUNDLE)
            self.assertFalse((Path(temporary) / "project.json").exists())


if __name__ == "__main__":
    unittest.main()
