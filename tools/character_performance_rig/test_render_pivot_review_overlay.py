import tempfile
import unittest
from pathlib import Path

from PIL import Image

from render_pivot_review_overlay import build_pivot_registry, group_pivot_markers, render_overlay, generate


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

    def test_coincident_violin_hand_and_contact_pivots_share_one_callout(self):
        registry = build_pivot_registry(self.spec, (200, 180))
        registry["nodes"].extend([
            {
                "id": "violin_grip",
                "label": "VIOLIN HAND",
                "pivot": {"x": 150, "y": 120},
                "group": "violin",
                "color_rgba": [90, 200, 218, 255],
            },
            {
                "id": "violin_body",
                "label": "VIOLIN CONTACT",
                "pivot": {"x": 150, "y": 120},
                "group": "violin",
                "color_rgba": [90, 200, 218, 255],
            },
        ])
        groups = group_pivot_markers(registry["nodes"])
        coincident = next(group for group in groups if len(group["ids"]) == 2)
        self.assertEqual(set(coincident["ids"]), {"violin_grip", "violin_body"})
        self.assertEqual(coincident["label"], "VIOLIN HAND / CONTACT")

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
