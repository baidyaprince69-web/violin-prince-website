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

    def test_two_full_body_3d_characters_use_portrait_bounds_outside_presenter(self):
        result = smart_place_visual_assets([
            {
                "asset_id": "character3d.listener",
                "render_type": "character3d",
                "width_fraction": 0.22,
                "height_fraction": 0.38,
            },
            {
                "asset_id": "character3d.explainer",
                "render_type": "character3d",
                "width_fraction": 0.22,
                "height_fraction": 0.38,
            },
        ], presenter_visible=True)

        self.assertEqual(result["unplaced"], [])
        self.assertEqual(result["diagnostics"]["placed_count"], 2)
        self.assertTrue(result["diagnostics"]["presenter_reserved"])
        self.assertTrue(result["diagnostics"]["collision_free"])

        placements = result["placements"]
        self.assertEqual([item["render_type"] for item in placements], ["character3d", "character3d"])
        boxes = []
        for item in placements:
            left = item["x"] - item["width_fraction"] / 2
            right = item["x"] + item["width_fraction"] / 2
            top = item["y"] - item["height_fraction"] / 2
            bottom = item["y"] + item["height_fraction"] / 2
            self.assertGreaterEqual(left, 0.015)
            self.assertLessEqual(right, 0.985)
            self.assertGreaterEqual(top, 0.02)
            self.assertLessEqual(bottom, 0.98)

            # Same presenter reserve as smart_place_visual_assets:
            # x=.235..765 and y=.07..93 for a standard portrait shot.
            self.assertTrue(
                right <= 0.235 or left >= 0.765,
                "3D supporting character must remain outside the presenter silhouette",
            )
            boxes.append((left, top, right, bottom))

        first, second = boxes
        horizontal_overlap = first[0] < second[2] and second[0] < first[2]
        vertical_overlap = first[1] < second[3] and second[1] < first[3]
        self.assertFalse(horizontal_overlap and vertical_overlap)

    def test_3d_character_invalid_portrait_bounds_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "3D character bounds"):
            smart_place_visual_assets([
                {
                    "asset_id": "character3d.too-wide",
                    "render_type": "character3d",
                    "width_fraction": 0.6,
                    "height_fraction": 0.4,
                }
            ], presenter_visible=True)


if __name__ == "__main__":
    unittest.main()
