import json
import tempfile
import unittest
from pathlib import Path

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
