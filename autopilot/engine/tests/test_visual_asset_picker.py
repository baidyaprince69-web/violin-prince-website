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
        with self.assertRaisesRegex(VisualAssetCatalogError, "exact licence name"):
            validate_catalog(malformed)


if __name__ == "__main__":
    unittest.main()
