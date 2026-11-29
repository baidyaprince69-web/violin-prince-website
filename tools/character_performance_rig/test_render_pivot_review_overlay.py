import tempfile
import unittest
from pathlib import Path

from PIL import Image

from render_pivot_review_overlay import build_pivot_registry, render_overlay, generate


class PivotReviewOverlayTests(unittest.TestCase):
    def setUp(self):
        self.spec = {
            "id": "violin-prince-performance",
            "performance_hierarchy": {
                "enabled": True,
                "nodes": [
                    {"id": "torso_jacket", "parent": None, "pivot": {"x": 100, "y": 100}},
                    {"id": "bow_grip", "parent": "bow_forearm", "pivot": {"x": 80, "y": 110}},
                    {"id": "bow", "parent": "bow_grip", "pivot": {"x": 95, "y": 105}},
                ],
            },
        }

    def test_registry_contains_all_pivots_and_review_only_status(self):
        registry = build_pivot_registry(self.spec, (200, 180))
        self.assertEqual(registry["status"], "PIVOT_VISUAL_REVIEW_ONLY")
        self.assertFalse(registry["production_approved"])
        self.assertEqual(registry["node_count"], 3)
        self.assertEqual(registry["nodes"][1]["pivot"], {"x": 80.0, "y": 110.0})
        self.assertEqual(registry["nodes"][1]["group"], "bow")

    def test_out_of_canvas_pivot_is_rejected(self):
        spec = {
            "performance_hierarchy": {
                "nodes": [{"id": "head_neck", "pivot": {"x": 250, "y": 10}}],
            }
        }
        with self.assertRaises(ValueError):
            build_pivot_registry(spec, (200, 180))

    def test_overlay_preserves_canvas_dimensions(self):
        assembly = Image.new("RGBA", (200, 180), (130, 130, 130, 255))
        registry = build_pivot_registry(self.spec, assembly.size)
        overlay = render_overlay(assembly, registry)
        self.assertEqual(overlay.size, (200, 180))
        self.assertEqual(assembly.getpixel((100, 100)), (130, 130, 130, 255))

    def test_generate_writes_png_and_machine_readable_registry(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            assembly = root / "assembly.png"
            spec_path = root / "spec.json"
            output = root / "pivot-review"
            Image.new("RGBA", (200, 180), (130, 130, 130, 255)).save(assembly)
            import json
            spec_path.write_text(json.dumps(self.spec), encoding="utf-8")
            report = generate(assembly, spec_path, output)
            self.assertEqual(report["status"], "PIVOT_VISUAL_REVIEW_ONLY")
            self.assertTrue((output / "pivot-review-overlay.png").is_file())
            self.assertTrue((output / "pivot-review-registry.json").is_file())


if __name__ == "__main__":
    unittest.main()
