import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from build_hierarchical_bow_arm_preview_v7 import (
    BOW_TIP,
    BOW_GRIP_ANCHOR,
    DURATION,
    ELBOW_PIVOT,
    HAND_PLACEMENT,
    LEFT_HAND_ROI,
    PARTS,
    UPPER_ARM_PLACEMENT,
    FOREARM_PLACEMENT,
    BOW_PLACEMENT,
    build_fixed_body_plate,
    build_hierarchy,
    build_left_finger_maps,
    fit_part_to_canvas,
    apply_matrix_to_point,
)


class HierarchicalBowArmV7Checks(unittest.TestCase):
    def test_all_four_approved_arm_parts_load_as_transparent_canvas_layers(self):
        placements = (
            UPPER_ARM_PLACEMENT,
            FOREARM_PLACEMENT,
            BOW_PLACEMENT,
            HAND_PLACEMENT,
        )
        for placement in placements:
            path = PARTS / placement["file"]
            self.assertTrue(path.is_file(), str(path))
            layer = fit_part_to_canvas(path, placement, (1376, 768))
            self.assertEqual(layer.shape, (768, 1376, 4))
            self.assertGreater(int(np.count_nonzero(layer[:, :, 3])), 1000)

    def test_bow_and_grip_hand_share_exact_wrist_parent_transform(self):
        matrices, report = build_hierarchy(1.0 / (4.0 * 0.62))
        self.assertTrue(np.array_equal(matrices["hand"], matrices["bow"]))
        self.assertEqual(report["hand_bow_attachment_error_px"], 0.0)
        self.assertGreater(abs(report["elbow_rotation_degrees"]), 7.0)
        self.assertGreater(abs(report["wrist_rotation_degrees"]), 0.5)

    def test_bow_tip_and_grip_have_visible_motion(self):
        grip_points = []
        bow_points = []
        for t in (0.0, 1.0 / (4.0 * 0.62), 1.0 / (2.0 * 0.62)):
            matrices, _ = build_hierarchy(t)
            grip_points.append(apply_matrix_to_point(matrices["hand"], BOW_GRIP_ANCHOR))
            bow_points.append(apply_matrix_to_point(matrices["bow"], BOW_TIP))
        grip_range = max(float(np.linalg.norm(np.asarray(p) - np.asarray(grip_points[0]))) for p in grip_points)
        bow_range = max(p[0] for p in bow_points) - min(p[0] for p in bow_points)
        self.assertGreater(grip_range, 5.0)
        self.assertGreater(bow_range, 35.0)

    def test_parent_hierarchy_uses_separate_shoulder_elbow_and_wrist_matrices(self):
        matrices, _ = build_hierarchy(1.0 / (4.0 * 0.62))
        self.assertFalse(np.array_equal(matrices["upper_arm"], matrices["forearm"]))
        self.assertFalse(np.array_equal(matrices["forearm"], matrices["hand"]))
        self.assertTrue(np.array_equal(matrices["hand"], matrices["bow"]))

    def test_fixed_body_plate_preserves_source_alpha_and_canvas(self):
        source = np.zeros((768, 1376, 4), dtype=np.uint8)
        source[:, :, :3] = (70, 80, 90)
        source[:, :, 3] = 0
        source[100:700, 450:980] = (35, 40, 45, 255)
        base, report = build_fixed_body_plate(source)
        self.assertEqual(base.shape, source.shape)
        self.assertTrue(np.array_equal(base[:, :, 3], source[:, :, 3]))
        self.assertTrue(report["source_alpha_preserved"])
        self.assertGreater(report["removed_original_arm_mask_pixels"], 10000)

    def test_left_hand_finger_controls_remain_local_and_stable(self):
        map_x, map_y, report = build_left_finger_maps(1376, 768, DURATION / 4.0)
        self.assertEqual(map_x.shape, (LEFT_HAND_ROI[3] - LEFT_HAND_ROI[1],
                                       LEFT_HAND_ROI[2] - LEFT_HAND_ROI[0]))
        self.assertEqual(map_y.shape, map_x.shape)
        self.assertEqual({x["name"] for x in report["finger_controls"]},
                         {"index", "middle", "ring", "pinky"})
        self.assertGreater(report["minimum_jacobian"], 0.55)
        self.assertLess(report["max_neighbor_vertex_delta_px"], 1.5)


if __name__ == "__main__":
    unittest.main()
