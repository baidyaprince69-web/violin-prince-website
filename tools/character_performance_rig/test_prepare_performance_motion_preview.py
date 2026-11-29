import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image

from prepare_performance_motion_preview import prepare


class FullBodyMotionPreviewStagingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo_root = Path(__file__).resolve().parents[2]
        cls.spec_path = (
            cls.repo_root / "autopilot/engine/assets/characters/"
            "violin-prince-performance-rig-review/performance-character-spec.json"
        )

    def test_stages_all_layers_and_shifts_pivots_into_portrait_crop(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "staged"
            report = prepare(self.spec_path, output)
            project = json.loads((output / "project.json").read_text(encoding="utf-8"))
            character = project["characters"][0]
            self.assertEqual(report["copied_asset_count"], 15)
            self.assertEqual(project["width"], 720)
            self.assertEqual(project["height"], 1280)
            self.assertEqual(character["canvas"], {"width": 500, "height": 768})
            self.assertEqual(len(character["performance_hierarchy"]["nodes"]), 15)
            self.assertEqual(project["duration_seconds"], 11.5)
            self.assertEqual(character["layers"][0]["src"].split("/")[0], "assets")
            self.assertLess(character["layers"][0]["x"], 500)
            self.assertLess(character["performance_hierarchy"]["nodes"][0]["pivot"]["x"], 500)
            self.assertTrue((output / "assets" / "characters" / character["id"]).is_dir())

    def test_motion_assets_apply_the_same_crop_and_rotation_as_static_assembly(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "staged"
            report = prepare(self.spec_path, output)
            project = json.loads((output / "project.json").read_text(encoding="utf-8"))
            character = project["characters"][0]
            asset_root = output / "assets" / "characters" / character["id"]
            expected_sizes = {
                "pelvis": (144, 52),
                "bow_forearm": (118, 55),
                "bow": (210, 220),
                "head_neck": (124, 186),
                "torso_jacket": (244, 297),
            }
            for layer_id, expected in expected_sizes.items():
                layer = next(item for item in character["layers"] if item["id"] == layer_id)
                with Image.open(asset_root / f"{layer_id}.png") as image:
                    self.assertEqual(image.size, expected, layer_id)
                    self.assertEqual(image.size, (layer["width"], layer["height"]))
            pelvis_manifest = next(item for item in report["copied_assets"] if item["id"] == "pelvis")
            self.assertEqual(pelvis_manifest["staging_method"], "same_fit_as_static_assembly")
            self.assertEqual(pelvis_manifest["applied_source_transform"]["crop_box"], [0, 0, 196, 52])
            bow_manifest = next(item for item in report["copied_assets"] if item["id"] == "bow")
            self.assertEqual(bow_manifest["applied_source_transform"]["rotation_degrees"], -43)
            # The original approved pelvis PNG must retain its original dimensions.
            with Image.open(self.spec_path.parent / "../violin-prince-cutout-review/parts/pelvis.png") as original:
                self.assertEqual(original.size, (196, 97))

    def test_small_detached_alpha_specks_are_removed_from_preview_only(self):
        from prepare_performance_motion_preview import remove_small_alpha_components
        source = Image.new("RGBA", (60, 60), (0, 0, 0, 0))
        pixels = source.load()
        for y in range(10, 50):
            for x in range(10, 50):
                pixels[x, y] = (30, 30, 30, 255)
        for y in range(0, 4):
            for x in range(0, 4):
                pixels[x, y] = (248, 248, 248, 255)
        cleaned, removed = remove_small_alpha_components(source, minimum_pixels=64)
        self.assertEqual(removed, 16)
        self.assertEqual(cleaned.getchannel("A").getpixel((0, 0)), 0)
        self.assertEqual(cleaned.getchannel("A").getpixel((20, 20)), 255)
        # The caller's source image is not mutated.
        self.assertEqual(source.getchannel("A").getpixel((0, 0)), 255)

    def test_checkerboard_edge_colors_are_removed_without_erasing_internal_white_details(self):
        from prepare_performance_motion_preview import remove_checkerboard_edge_pixels
        image = Image.new("RGBA", (50, 50), (0, 0, 0, 0))
        pixels = image.load()
        # Main garment silhouette.
        for y in range(10, 40):
            for x in range(10, 40):
                pixels[x, y] = (30, 30, 30, 255)
        # Checkerboard-colored speck attached to the outer left edge.
        for y in range(15, 19):
            for x in range(8, 12):
                pixels[x, y] = (248, 248, 248, 255)
        # An internal white detail, like a shirt highlight, must be preserved.
        for y in range(22, 25):
            for x in range(22, 25):
                pixels[x, y] = (248, 248, 248, 255)

        cleaned, removed = remove_checkerboard_edge_pixels(
            image, palette=(248, 200), tolerance=12
        )
        self.assertGreater(removed, 0)
        self.assertEqual(cleaned.getchannel("A").getpixel((8, 15)), 0)
        self.assertEqual(cleaned.getchannel("A").getpixel((24, 23)), 255)
        self.assertEqual(cleaned.getchannel("A").getpixel((20, 20)), 255)
        # Source is immutable.
        self.assertEqual(image.getchannel("A").getpixel((8, 15)), 255)

    def test_exact_checkerboard_key_preserves_skin_near_white_and_shoe_zone(self):
        from prepare_performance_motion_preview import remove_exact_checkerboard_gray_pixels
        image = Image.new("RGBA", (100, 100), (30, 30, 30, 255))
        pixels = image.load()
        pixels[15, 15] = (248, 248, 248, 255)
        pixels[20, 20] = (200, 200, 200, 255)
        pixels[25, 25] = (220, 160, 120, 255)  # Skin tone, not neutral checkerboard.
        pixels[30, 30] = (235, 235, 235, 255)  # Near-white detail, outside tolerance.
        pixels[50, 90] = (248, 248, 248, 255)  # Shoe/lace zone is protected.

        cleaned, removed = remove_exact_checkerboard_gray_pixels(
            image, palette=(248, 200), tolerance=3, preserve_bottom_pixels=20
        )
        alpha = cleaned.getchannel("A")
        self.assertEqual(removed, 2)
        self.assertEqual(alpha.getpixel((15, 15)), 0)
        self.assertEqual(alpha.getpixel((20, 20)), 0)
        self.assertEqual(alpha.getpixel((25, 25)), 255)
        self.assertEqual(alpha.getpixel((30, 30)), 255)
        self.assertEqual(alpha.getpixel((50, 90)), 255)
        # The caller's original image is never modified.
        self.assertEqual(image.getchannel("A").getpixel((15, 15)), 255)

    def test_small_checkerboard_regions_are_removed_but_large_white_and_shoe_details_remain(self):
        from prepare_performance_motion_preview import remove_small_checkerboard_color_regions
        image = Image.new("RGBA", (100, 100), (30, 30, 30, 255))
        pixels = image.load()
        # Small enclosed checkerboard patch on a dark clothing layer.
        for y in range(10, 15):
            for x in range(10, 15):
                pixels[x, y] = (248, 248, 248, 255)
        # A larger neutral highlight must not be removed by the small-region rule.
        for y in range(25, 55):
            for x in range(25, 55):
                pixels[x, y] = (248, 248, 248, 255)
        # Warm skin-tone colors are never candidates.
        for y in range(60, 65):
            for x in range(10, 15):
                pixels[x, y] = (220, 160, 120, 255)
        # The bottom shoe/lace zone is explicitly protected.
        for y in range(90, 95):
            for x in range(70, 75):
                pixels[x, y] = (248, 248, 248, 255)

        cleaned, removed = remove_small_checkerboard_color_regions(
            image,
            palette=(248, 200),
            tolerance=24,
            max_component_pixels=768,
            preserve_bottom_pixels=20,
        )
        alpha = cleaned.getchannel("A")
        self.assertEqual(removed, 25)
        self.assertEqual(alpha.getpixel((12, 12)), 0)
        self.assertEqual(alpha.getpixel((30, 30)), 255)
        self.assertEqual(alpha.getpixel((12, 62)), 255)
        self.assertEqual(alpha.getpixel((72, 92)), 255)
        self.assertEqual(image.getchannel("A").getpixel((12, 12)), 255)

    def test_preview_never_enables_production_or_publishing(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "staged"
            prepare(self.spec_path, output)
            project = json.loads((output / "project.json").read_text(encoding="utf-8"))
            self.assertFalse(project["diagnostics"]["production_approved"])
            self.assertEqual(project["diagnostics"]["publishing"], "disabled")

    def test_rejects_writing_a_production_approved_profile(self):
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            spec = json.loads(self.spec_path.read_text(encoding="utf-8"))
            spec["production_approved"] = True
            fake = temp_path / "profile.json"
            fake.write_text(json.dumps(spec), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "production_approved=false"):
                prepare(fake, temp_path / "out")


if __name__ == "__main__":
    unittest.main()
