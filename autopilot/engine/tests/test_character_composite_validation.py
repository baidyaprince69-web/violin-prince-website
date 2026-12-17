"""Tests for presenter-safe composite evidence without violin-performance requirements."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

SPIKE = Path(__file__).resolve().parents[1] / "animation2d" / "3d-character-spike"
sys.path.insert(0, str(SPIKE))

from validate_character_composite import validate_composite  # noqa: E402


class CharacterCompositeValidationTests(unittest.TestCase):
    def make_case(self, directory: Path):
        presenter = directory / "presenter.png"
        Image.new("RGBA", (720, 1280), (30, 20, 10, 255)).save(presenter)
        frames = directory / "snapshots"
        frames.mkdir()
        for index in range(6):
            Image.new("RGBA", (720, 1280), (20 + index, 30, 40, 255)).save(frames / f"frame-{index:02d}.png")
        layout = {
            "schema_version": 1,
            "canvas": {"width": 720, "height": 1280},
            "review_candidate": True,
            "presenter_reserved": True,
            "presenter_background": "assets/presenter-review-reference.png",
            "actors": [
                {"character_id": "mint.scientist.lab-coat", "gesture": "listening", "x": 0.13, "y": 0.56, "width_fraction": 0.2, "height_fraction": 0.48},
                {"character_id": "mint.musician.violinist", "gesture": "explaining", "x": 0.87, "y": 0.56, "width_fraction": 0.2, "height_fraction": 0.48},
            ],
        }
        return layout, presenter, frames

    def test_general_presenter_scientist_musician_scene_passes_without_bowing(self):
        with tempfile.TemporaryDirectory() as temp:
            layout, presenter, frames = self.make_case(Path(temp))
            result = validate_composite(
                layout=layout,
                expected_character_ids=["mint.scientist.lab-coat", "mint.musician.violinist"],
                presenter_image="assets/presenter-review-reference.png",
                presenter_image_path=presenter,
                snapshots_dir=frames,
            )
            self.assertEqual(result["status"], "passed")
            self.assertEqual(result["gestures"], ["listening", "explaining"])
            self.assertEqual(result["frame_count"], 6)

    def test_missing_presenter_layer_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            layout, presenter, frames = self.make_case(Path(temp))
            layout["presenter_background"] = None
            with self.assertRaisesRegex(ValueError, "does not reference"):
                validate_composite(layout=layout, expected_character_ids=["mint.scientist.lab-coat", "mint.musician.violinist"], presenter_image="assets/presenter-review-reference.png", presenter_image_path=presenter, snapshots_dir=frames)

    def test_wrong_characters_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            layout, presenter, frames = self.make_case(Path(temp))
            with self.assertRaisesRegex(ValueError, "Unexpected composite characters"):
                validate_composite(layout=layout, expected_character_ids=["mint.scientist.lab-coat", "mint.educator.school-teacher"], presenter_image="assets/presenter-review-reference.png", presenter_image_path=presenter, snapshots_dir=frames)

    def test_performance_only_bowing_is_not_a_general_composite_requirement(self):
        with tempfile.TemporaryDirectory() as temp:
            layout, presenter, frames = self.make_case(Path(temp))
            layout["actors"][1]["gesture"] = "bowing"
            with self.assertRaisesRegex(ValueError, "listening/explaining"):
                validate_composite(layout=layout, expected_character_ids=["mint.scientist.lab-coat", "mint.musician.violinist"], presenter_image="assets/presenter-review-reference.png", presenter_image_path=presenter, snapshots_dir=frames)

    def test_too_few_or_transparent_frames_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            layout, presenter, frames = self.make_case(Path(temp))
            (frames / "frame-05.png").unlink()
            with self.assertRaisesRegex(ValueError, "at least six"):
                validate_composite(layout=layout, expected_character_ids=["mint.scientist.lab-coat", "mint.musician.violinist"], presenter_image="assets/presenter-review-reference.png", presenter_image_path=presenter, snapshots_dir=frames)

    def test_overlapping_supporting_actors_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            layout, presenter, frames = self.make_case(Path(temp))
            layout["actors"][1]["x"] = layout["actors"][0]["x"]
            with self.assertRaisesRegex(ValueError, "placement boxes overlap"):
                validate_composite(layout=layout, expected_character_ids=["mint.scientist.lab-coat", "mint.musician.violinist"], presenter_image="assets/presenter-review-reference.png", presenter_image_path=presenter, snapshots_dir=frames)


if __name__ == "__main__":
    unittest.main()
