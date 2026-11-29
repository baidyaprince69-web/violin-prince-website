import json
import tempfile
import unittest
from pathlib import Path

from validate_performance_rig import BlueprintError, validate_blueprint


class PerformanceRigBlueprintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo_root = Path(__file__).resolve().parents[2]
        cls.spec_path = (
            cls.repo_root / "autopilot/engine/assets/characters/"
            "violin-prince-performance-rig-review/performance-rig-spec.json"
        )

    def test_blueprint_validates_all_twenty_approved_cutouts(self):
        report = validate_blueprint(self.repo_root, self.spec_path)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["validated_part_count"], 20)
        self.assertFalse(report["production_approved"])
        self.assertEqual(report["publishing"], "disabled")

    def test_all_required_violin_performance_parts_are_selected(self):
        report = validate_blueprint(self.repo_root, self.spec_path)
        ids = {item["id"] for item in report["validated_parts"] if item["use"] in {"primary", "performance_pose"}}
        self.assertTrue({
            "torso_jacket", "pelvis", "left_leg", "right_leg",
            "hand_grip_violin_neck", "hand_grip_bow",
            "violin_body_horizontal", "violin_neck", "violin_scroll", "bow_diagonal"
        }.issubset(ids))

    def test_blueprint_is_not_misreported_as_an_assembled_rig(self):
        report = validate_blueprint(self.repo_root, self.spec_path)
        self.assertEqual(report["assembly_status"], "pending_layout_calibration")
        self.assertTrue(report["renderer_gaps"])

    def test_cycle_in_hierarchy_is_rejected(self):
        from validate_performance_rig import _assert_acyclic
        parts = [
            {"id": "a", "parent": "b"},
            {"id": "b", "parent": "a"},
        ]
        with self.assertRaisesRegex(BlueprintError, "cycle"):
            _assert_acyclic(parts)


if __name__ == "__main__":
    unittest.main()
