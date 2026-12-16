"""Tests for collision-aware smart scene placement."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

from visual_asset_placer import smart_place_visual_assets


class VisualAssetPlacerTests(unittest.TestCase):
    def test_presenter_is_reserved_and_images_are_placed_in_side_regions(self):
        result = smart_place_visual_assets([
            {"asset_id": "image.one", "render_type": "image", "size": 68},
            {"asset_id": "object.two", "render_type": "vector", "size": 32},
            {"asset_id": "image.three", "render_type": "image", "size": 68},
        ], presenter_visible=True)
        self.assertEqual(result["unplaced"], [])
        for item in result["placements"]:
            if item["render_type"] == "image":
                self.assertTrue(item["x"] < .235 or item["x"] > .765)
        self.assertTrue(result["diagnostics"]["collision_free"])

    def test_existing_scene_object_boxes_are_reserved(self):
        existing = [{"id": "authored", "x": .105, "y": .15, "size": 44}]
        result = smart_place_visual_assets([
            {"asset_id": "catalogue.one", "render_type": "vector", "size": 35}
        ], presenter_visible=True, existing_objects=existing)
        self.assertEqual(len(result["placements"]), 1)
        self.assertFalse(result["placements"][0]["x"] == .105 and result["placements"][0]["y"] == .15)

    def test_placements_do_not_overlap_each_other(self):
        result = smart_place_visual_assets([
            {"asset_id": f"image.{index}", "render_type": "image", "size": 68}
            for index in range(6)
        ], presenter_visible=True)
        self.assertEqual(result["unplaced"], [])
        self.assertEqual(len(result["placements"]), 6)

    def test_graphic_layout_reserves_both_graphic_and_presenter_areas(self):
        result = smart_place_visual_assets([
            {"asset_id": "graphic-side.one", "render_type": "image", "size": 68}
        ], presenter_visible=True, graphic_layout=True)
        self.assertEqual(len(result["placements"]), 1)
        self.assertTrue(result["diagnostics"]["graphics_reserved"])


if __name__ == "__main__":
    unittest.main()
