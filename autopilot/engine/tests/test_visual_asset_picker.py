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
        self.assertGreaterEqual(report["visual_modes"], 6)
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
        self.assertIn("object.violin", ids)
        violin = next(item for item in result["selected_assets"] if item["asset_id"] == "object.violin")
        self.assertEqual(violin["render_binding"]["stagecraft_kind"], "violin")
        self.assertEqual(violin["selected_behavior"]["value"], "pulse")

    def test_missing_soundpost_asset_is_reported_without_fabricated_substitute(self):
        result = pick_visual_assets({
            "topic": "How does a violin soundpost affect sound?",
            "shot_purpose": "explain",
            "required_concepts": ["soundpost"],
            "concept_tags": ["violin", "vibration"],
        }, self.catalog)
        self.assertEqual(result["status"], "asset_gap")
        self.assertEqual(result["asset_gaps"][0]["concept"], "soundpost")
        selected_ids = {item["asset_id"] for item in result["selected_assets"]}
        self.assertIn("object.violin", selected_ids)
        self.assertNotIn("object.gear", selected_ids)
        self.assertFalse(any(item["asset_id"].startswith("decorative.") for item in result["selected_assets"]))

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

    def test_unknown_required_concept_becomes_asset_gap(self):
        result = pick_visual_assets({
            "topic": "A violin soundpost cutaway",
            "required_concepts": ["soundpost-cutaway"],
            "concept_tags": ["violin"],
        }, self.catalog)
        self.assertEqual(result["status"], "asset_gap")
        self.assertEqual(result["asset_gaps"][0]["concept"], "soundpost-cutaway")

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
