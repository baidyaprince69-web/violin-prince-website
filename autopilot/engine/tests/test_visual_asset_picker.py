"""Regression tests for the deterministic visual asset catalogue and picker."""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

from visual_asset_picker import (
    VisualAssetCatalogError,
    load_catalog,
    pick_visual_assets,
    validate_catalog,
    validate_engine_contract,
)


class VisualAssetPickerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog()

    def test_catalog_references_existing_renderer_contracts(self):
        report = validate_engine_contract(self.catalog, ENGINE)
        self.assertGreaterEqual(report["assets_checked"], 15)
        self.assertGreaterEqual(report["behaviors_checked"], 20)
        self.assertGreaterEqual(report["stagecraft_kinds"], 10)
        self.assertGreaterEqual(report["stagecraft_motions"], 10)
        self.assertGreaterEqual(report["visual_modes"], 7)
        self.assertGreaterEqual(report["character_gestures"], 10)

    def test_violin_mechanism_topic_selects_violin_assets_and_pulse(self):
        result = pick_visual_assets({
            "topic": "How violin strings transfer vibration through the bridge",
            "narration": "The bridge passes string vibration into the wooden soundboard.",
            "shot_purpose": "explain",
            "required_concepts": ["violin"],
            "concept_tags": ["bridge", "strings", "vibration"],
            "preferred_behaviors": ["pulse"],
        }, self.catalog)
        ids = {item["asset_id"] for item in result["selected_assets"]}
        self.assertEqual(result["status"], "selected")
        self.assertIn("plate.violin.mechanism", ids)
        mechanism = next(item for item in result["selected_assets"] if item["asset_id"] == "plate.violin.mechanism")
        self.assertEqual(mechanism["render_binding"]["visual_mode"], "mechanism_illustration")
        self.assertIn("object.violin", ids)
        violin = next(item for item in result["selected_assets"] if item["asset_id"] == "object.violin")
        self.assertEqual(violin["render_binding"]["stagecraft_kind"], "violin")
        self.assertEqual(violin["selected_behavior"]["value"], "pulse")

    def test_soundpost_and_bass_bar_topic_selects_the_original_internal_anatomy_plate(self):
        result = pick_visual_assets({
            "topic": "How the violin soundpost and bass bar support the top and back plates",
            "narration": "The spruce bass bar runs lengthwise beneath the G-side bridge foot. The soundpost stands between the top and back plates, just behind the E-side bridge foot.",
            "shot_purpose": "explain",
            "required_concepts": ["soundpost", "bass-bar"],
            "concept_tags": ["violin", "bridge", "vibration"],
        }, self.catalog)
        self.assertEqual(result["status"], "selected")
        self.assertEqual(result["asset_gaps"], [])
        selected_ids = {item["asset_id"] for item in result["selected_assets"]}
        self.assertIn("plate.violin.internal-anatomy", selected_ids)
        self.assertIn("object.violin", selected_ids)
        self.assertNotIn("object.gear", selected_ids)
        self.assertFalse(any(item["asset_id"].startswith("decorative.") for item in result["selected_assets"]))
        plate = next(item for item in result["selected_assets"] if item["asset_id"] == "plate.violin.internal-anatomy")
        self.assertEqual(plate["render_binding"]["visual_mode"], "internal_anatomy_illustration")

    def test_melody_topic_selects_melody_plate_and_music_note(self):
        result = pick_visual_assets({
            "topic": "How a melody moves through different pitches",
            "shot_purpose": "explain",
            "required_concepts": ["melody"],
            "concept_tags": ["pitch", "note-sequence"],
        }, self.catalog)
        ids = {item["asset_id"] for item in result["selected_assets"]}
        self.assertEqual(result["status"], "selected")
        self.assertIn("plate.music.melody-map", ids)
        self.assertIn("object.music-note", ids)

    def test_decorative_geometry_is_never_selected_by_default(self):
        result = pick_visual_assets({
            "topic": "How a violin bridge transfers vibration",
            "required_concepts": ["bridge"],
            "concept_tags": ["violin", "vibration"],
            "shot_purpose": "explain",
        }, self.catalog)
        self.assertGreater(result["provenance"]["excluded_decorative_count"], 0)
        self.assertFalse(any(item["asset_id"].startswith("decorative.") for item in result["selected_assets"]))

    def test_character_is_only_included_when_requested(self):
        omitted = pick_visual_assets({
            "topic": "Explain violin bowing",
            "concept_tags": ["violin"],
        }, self.catalog)
        included = pick_visual_assets({
            "topic": "Explain violin bowing",
            "concept_tags": ["violin"],
            "include_character": True,
            "preferred_behaviors": ["gesture.violin_bow"],
        }, self.catalog)
        self.assertFalse(any(item["type"] == "character" for item in omitted["selected_assets"]))
        character = next(item for item in included["selected_assets"] if item["type"] == "character")
        self.assertEqual(character["selected_behavior"]["id"], "gesture.violin_bow")

    def test_preferred_behaviours_accept_engine_values_with_underscore_or_hyphen(self):
        result = pick_visual_assets({
            "topic": "Musical notes move across a melody",
            "concept_tags": ["melody"],
            "preferred_behaviors": ["travel-left"],
        }, self.catalog)
        note = next(item for item in result["selected_assets"] if item["asset_id"] == "object.music-note")
        self.assertEqual(note["selected_behavior"]["value"], "travel_left")

    def test_object_limit_cannot_exceed_renderer_contract(self):
        with self.assertRaisesRegex(VisualAssetCatalogError, "1 to 4"):
            pick_visual_assets({"topic": "music", "max_objects": 5}, self.catalog)

    def test_soundpost_cutaway_concept_selects_the_dedicated_cutaway_plate(self):
        result = pick_visual_assets({
            "topic": "A violin soundpost cutaway",
            "shot_purpose": "explain",
            "required_concepts": ["soundpost-cutaway"],
            "concept_tags": ["violin", "bridge"],
        }, self.catalog)
        self.assertEqual(result["status"], "selected")
        self.assertEqual(result["asset_gaps"], [])
        cutaway = next(
            item for item in result["selected_assets"]
            if item["asset_id"] == "plate.violin.internal-cutaway"
        )
        self.assertEqual(cutaway["render_binding"]["visual_mode"], "violin_internal_cutaway")

    
    def test_mint_instrument_images_are_available_to_the_picker(self):
        cases = [
            ("violin bowing", "image.mint.violin", "violin.png"),
            ("cello strings", "image.mint.cello", "cello.png"),
            ("grand piano keys", "image.mint.grand-piano", "grand-piano.png"),
            ("acoustic guitar", "image.mint.acoustic-guitar", "acoustic-guitar.png"),
            ("drum kit percussion", "image.mint.drum-kit", "drum-kit.png"),
            ("synthesizer keyboard", "image.mint.synthesizer-keyboard", "synthesizer-keyboard.png"),
            ("studio condenser microphone recording", "image.mint.studio-condenser-microphone", "studio-condenser-microphone.png"),
            ("turntable record player", "image.mint.turntable-record-player", "turntable-record-player.png"),
        ]
        for topic, expected_id, filename in cases:
            with self.subTest(topic=topic):
                required = (
                    ["synthesizer"] if expected_id == "image.mint.synthesizer-keyboard"
                    else ["turntable"] if expected_id == "image.mint.turntable-record-player"
                    else ["microphone"] if expected_id == "image.mint.studio-condenser-microphone"
                    else ["grand-piano"] if expected_id == "image.mint.grand-piano"
                    else [expected_id.rsplit(".", 1)[-1].replace("-", " ")]
                )
                result = pick_visual_assets({
                    "topic": topic, "required_concepts": required, "max_objects": 1
                }, self.catalog)
                selected = next(item for item in result["selected_assets"] if item["asset_id"] == expected_id)
                binding = selected["render_binding"]
                self.assertEqual(binding["stagecraft_kind"], "image_asset")
                self.assertEqual(binding["image_asset_source"]["filename"], filename)
                self.assertEqual(selected["selected_behavior"]["type"], "object_motion")

    def test_catalogue_exposes_distinct_purpose_based_libraries(self):
        libraries = {item["id"]: item for item in self.catalog["libraries"]}
        for library_id in (
            "characters", "musical-instruments", "audio-production", "music-theory",
            "science-education", "education-learning", "everyday-technology",
            "nature-world", "mechanics-machinery", "technical-visuals",
        ):
            self.assertIn(library_id, libraries)
            self.assertTrue(libraries[library_id]["asset_ids"])
        self.assertEqual(len(self.catalog["assets"]), 48)
        characters = next(item for item in self.catalog["libraries"] if item["id"] == "characters")
        self.assertEqual(len(characters["asset_ids"]), 4)

    def test_smart_picker_reaches_science_education_and_everyday_libraries(self):
        cases = [
            ("How a microscope magnifies a specimen", "object.microscope", "science-education"),
            ("DNA carries genetic information", "object.dna", "science-education"),
            ("A book helps explain a new idea", "object.book", "education-learning"),
            ("How a smartphone connects people", "object.smartphone", "everyday-technology"),
            ("How a camera records video", "object.camera", "everyday-technology"),
            ("A plant grows toward the light", "object.plant", "nature-world"),
            ("How a clock measures time", "object.clock", "everyday-technology"),
        ]
        for topic, expected_id, library_id in cases:
            with self.subTest(topic=topic):
                result = pick_visual_assets({"topic": topic, "max_objects": 3}, self.catalog)
                selected = next(item for item in result["selected_assets"] if item["asset_id"] == expected_id)
                self.assertIn(library_id, selected["library_ids"])
                self.assertEqual(
                    selected["render_binding"]["stagecraft_kind"],
                    expected_id.split(".", 1)[1].replace("-", "_"),
                )

    def test_character_library_uses_the_real_runtime_rig_manifest(self):
        report = validate_engine_contract(self.catalog, ENGINE)
        character = next(item for item in self.catalog["assets"] if item["id"] == "character.violin-prince")
        self.assertEqual(character["source"]["path"], "autopilot/engine/assets/characters/violin-prince-rig")
        self.assertTrue(character["source"]["manifest_path"].endswith("/character.json"))
        self.assertEqual(character["source"]["character_id"], "violin-prince")
        self.assertGreaterEqual(report["libraries_checked"], 10)
        self.assertEqual(character["character_profiles"]["active_profile"], "explainer_presenter")
        performance = next(
            item for item in character["character_profiles"]["profiles"]
            if item["id"] == "violin_performance_reference"
        )
        self.assertEqual(performance["status"], "source_available_validation_required")

    def test_existing_stagecraft_object_is_not_selected_twice(self):
        result = pick_visual_assets({
            "topic": "How a microscope works",
            "concept_tags": ["science"],
            "existing_object_kinds": ["microscope"],
            "max_objects": 3,
        }, self.catalog)
        self.assertFalse(any(
            item["render_binding"].get("stagecraft_kind") == "microscope"
            for item in result["selected_assets"]
        ))

    def test_supporting_character_library_selects_roles_from_story_context(self):
        cases = [
            ("A scientist investigates a biology experiment", "character.scientist", "science-education"),
            ("The teacher explains a new lesson to the class", "character.educator", "education-learning"),
            ("A musician prepares for a rehearsal on stage", "character.musician", "musical-instruments"),
        ]
        for topic, expected_id, library_id in cases:
            with self.subTest(topic=topic):
                result = pick_visual_assets({
                    "topic": topic,
                    "include_supporting_characters": True,
                    "max_supporting_characters": 1,
                    "max_objects": 1,
                }, self.catalog)
                selected = next(
                    item for item in result["selected_assets"]
                    if item["asset_id"] == expected_id
                )
                self.assertEqual(selected["type"], "character")
                self.assertEqual(selected["character_role"], "supporting")
                self.assertIn(library_id, selected["library_ids"])
                self.assertEqual(selected["render_binding"]["source"]["kind"], "stagecraft_character")
                self.assertEqual(selected["render_binding"]["stagecraft_kind"], expected_id.rsplit(".", 1)[1])
                self.assertEqual(selected["selected_behavior"]["value"], "sway")

    def test_presenter_and_supporting_characters_are_selected_as_separate_roles(self):
        result = pick_visual_assets({
            "topic": "A scientist demonstrates a violin experiment",
            "required_concepts": ["scientist"],
            "concept_tags": ["violin"],
            "include_character": True,
            "include_supporting_characters": True,
            "max_supporting_characters": 1,
        }, self.catalog)
        selected = {item["asset_id"] for item in result["selected_assets"] if item["type"] == "character"}
        self.assertIn("character.violin-prince", selected)
        self.assertIn("character.scientist", selected)
        self.assertEqual(len(selected), 2)

    def test_mint_assets_have_verified_cc0_and_pinned_downloads(self):
        mint_assets = [item for item in self.catalog["assets"] if item["source"]["kind"] == "mint_cc0_image"]
        self.assertEqual(len(mint_assets), 8)
        for asset in mint_assets:
            self.assertEqual(asset["license"]["license_name"], "CC0 1.0 Universal")
            self.assertRegex(asset["source"]["sha256"], r"^[a-f0-9]{64}$")
            self.assertTrue(asset["source"]["url"].startswith("https://mint.gg/free-3d-models/png/"))

    def test_duplicate_asset_ids_are_rejected(self):
        malformed = copy.deepcopy(self.catalog)
        malformed["assets"].append(copy.deepcopy(malformed["assets"][0]))
        with self.assertRaisesRegex(VisualAssetCatalogError, "Duplicate asset ID"):
            validate_catalog(malformed)

    def test_external_assets_require_exact_verified_licence_details(self):
        malformed = copy.deepcopy(self.catalog)
        asset = copy.deepcopy(malformed["assets"][0])
        asset["id"] = "external.test-asset"
        asset["source"] = {"kind": "external", "path": "external/test.svg"}
        asset["license"] = {"kind": "unknown", "status": "verified"}
        malformed["assets"].append(asset)
        malformed["libraries"][0]["asset_ids"].append(asset["id"])
        with self.assertRaisesRegex(VisualAssetCatalogError, "exact licence name"):
            validate_catalog(malformed)


    def test_strict_vibrato_fingerboard_match_excludes_unrelated_string_instruments(self):
        result = pick_visual_assets({
            "topic": "How a violin stopping finger creates vibrato",
            "narration": "The fingertip rocks along the string and changes its effective length.",
            "description": "Use a close violin fingerboard illustration.",
            "required_concepts": ["vibrato-fingerboard"],
            "strict_required_match": True,
            "concept_tags": ["strings", "instrument", "sound"],
            "max_objects": 3,
        }, self.catalog)
        self.assertEqual(result["status"], "selected")
        ids = {item["asset_id"] for item in result["selected_assets"]}
        self.assertEqual(ids, {"plate.violin.vibrato-fingerboard"})
        self.assertTrue(result["strict_required_match"])
        self.assertEqual(result["asset_gaps"], [])

    def test_strict_vibrato_spectrum_match_does_not_fall_back_to_synth_or_cello(self):
        result = pick_visual_assets({
            "topic": "Pitch and harmonic spectrum through violin vibrato",
            "narration": "Vibrato changes pitch and the strength of the harmonics.",
            "required_concepts": ["vibrato-spectrum"],
            "strict_required_match": True,
            "concept_tags": ["instrument", "sound", "strings"],
            "max_objects": 3,
        }, self.catalog)
        self.assertEqual(result["status"], "selected")
        ids = {item["asset_id"] for item in result["selected_assets"]}
        self.assertEqual(ids, {"plate.violin.vibrato-spectrum"})
        self.assertNotIn("image.mint.cello", ids)
        self.assertNotIn("image.mint.synthesizer-keyboard", ids)

    def test_strict_quantization_match_requires_the_exact_digital_audio_plate(self):
        result = pick_visual_assets({
            "topic": "Audio bit depth and quantization steps",
            "narration": "More available amplitude levels follow the same signal more closely.",
            "required_concepts": ["quantization-steps"],
            "strict_required_match": True,
            "concept_tags": ["sound", "instrument", "production"],
        }, self.catalog)
        self.assertEqual(result["status"], "selected")
        self.assertEqual(
            {item["asset_id"] for item in result["selected_assets"]},
            {"plate.audio.quantization-steps"},
        )



    def test_strict_melody_triad_and_neighbor_select_their_own_exact_vector_modes(self):
        cases = [
            ("melody-triad", "melody_triad", "plate.music.melody-triad"),
            ("melody-neighbor", "melody_neighbor", "plate.music.melody-neighbor"),
        ]
        for concept, mode, asset_id in cases:
            with self.subTest(concept=concept):
                result = pick_visual_assets({
                    "topic": "How a minor triad shapes a melodic motive",
                    "narration": "Three chord tones create a motive. A neighbor note decorates it.",
                    "required_concepts": [concept],
                    "strict_required_match": True,
                    "concept_tags": ["melody", "pitch", "music-theory"],
                    "preferred_libraries": ["music-theory", "technical-visuals"],
                    "max_objects": 3,
                }, self.catalog)
                self.assertEqual(result["status"], "selected")
                self.assertEqual(len(result["selected_assets"]), 1)
                selected = result["selected_assets"][0]
                self.assertEqual(selected["asset_id"], asset_id)
                self.assertEqual(selected["render_binding"]["source"]["visual_mode"], mode)
                self.assertEqual(result["asset_gaps"], [])

    def test_strict_picker_reports_missing_visual_instead_of_using_generic_match(self):
        result = pick_visual_assets({
            "topic": "An unsupported diagram topic with generic audio words",
            "narration": "This mentions sound, strings and an instrument.",
            "required_concepts": ["visual-concept-not-in-catalogue"],
            "strict_required_match": True,
            "concept_tags": ["sound", "strings", "instrument"],
        }, self.catalog)
        self.assertEqual(result["status"], "asset_gap")
        self.assertEqual(result["selected_assets"], [])
        self.assertEqual(result["asset_gaps"][0]["concept"], "visual-concept-not-in-catalogue")

    def test_strict_picker_requires_explicit_required_visual_concepts(self):
        with self.assertRaisesRegex(VisualAssetCatalogError, "required_concepts"):
            pick_visual_assets({
                "topic": "Violin audio illustration",
                "strict_required_match": True,
            }, self.catalog)


if __name__ == "__main__":
    unittest.main()
