import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image

from assemble_performance_preview import build


class AssemblyPreviewTests(unittest.TestCase):
    def test_builds_static_assembly_and_alignment_evidence(self):
        repo = Path(__file__).resolve().parents[2]
        layout = repo / "autopilot/engine/assets/characters/violin-prince-performance-rig-review/assembly-layout.json"
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "preview"
            report = build(layout, output)
            self.assertEqual(report["status"], "ASSEMBLED_CANDIDATE_NEEDS_HUMAN_VISUAL_REVIEW")
            self.assertFalse(report["production_approved"])
            self.assertGreaterEqual(report["placed_layer_count"], 13)
            for name in (
                "assembled_full_body_candidate.png",
                "assembled_full_body_checkerboard.png",
                "reference_alignment_overlay.png",
                "assembly_comparison_board.png",
                "assembly-report.json",
            ):
                self.assertTrue((output / name).is_file(), name)
            with Image.open(output / "assembled_full_body_candidate.png") as image:
                self.assertEqual(image.size, (1360, 768))
                self.assertEqual(image.mode, "RGBA")

    def test_stretch_option_fits_full_leg_length_without_changing_canvas(self):
        from assemble_performance_preview import fit_layer
        source = Image.new("RGBA", (40, 100), (20, 20, 20, 255))
        fitted = fit_layer(source, [0, 0, 40, 150], 0, stretch=True)
        self.assertEqual(fitted.size, (40, 150))


    def test_source_crop_box_limits_pelvis_to_waistband_pixels(self):
        from assemble_performance_preview import fit_layer
        source = Image.new("RGBA", (196, 97), (0, 0, 0, 255))
        pixels = source.load()
        for y in range(52, 97):
            for x in range(196):
                pixels[x, y] = (220, 20, 20, 255)
        fitted = fit_layer(
            source,
            [0, 0, 196, 52],
            0,
            stretch=False,
            crop_box=[0, 0, 196, 52],
        )
        self.assertEqual(fitted.height, 52)
        self.assertTrue(all(pixel[0] != 220 for pixel in fitted.getdata()))

    def test_layout_uses_only_existing_part_files(self):
        repo = Path(__file__).resolve().parents[2]
        layout = json.loads((repo / "autopilot/engine/assets/characters/violin-prince-performance-rig-review/assembly-layout.json").read_text())
        root = repo / layout["cutout_root"]
        for item in layout["placements"]:
            self.assertTrue((root / item["file"]).is_file(), item["file"])


if __name__ == "__main__":
    unittest.main()
