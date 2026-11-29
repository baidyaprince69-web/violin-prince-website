import math
import unittest

import numpy as np

from build_two_hand_articulation_preview_v5 import (
    BOW_GRIP_PROTECT_ELLIPSE,
    DURATION,
    LEFT_FINGER_CONTROLS,
    LEFT_HAND_ROI,
    RIGHT_ARM_ROI,
    alpha_composite_rgba,
    build_left_finger_maps,
    build_right_arm_maps,
    extract_bow_and_clean_plate,
    shift_bow,
)


class TwoHandArticulationV5Checks(unittest.TestCase):
    def test_left_hand_has_distinct_visible_finger_controls(self):
        map_x, map_y, report = build_left_finger_maps(1376, 768, DURATION / 5.4)
        self.assertEqual(map_x.shape, (LEFT_HAND_ROI[3] - LEFT_HAND_ROI[1],
                                       LEFT_HAND_ROI[2] - LEFT_HAND_ROI[0]))
        self.assertEqual(map_y.shape, map_x.shape)
        self.assertEqual({x["name"] for x in report["finger_controls"]},
                         {"thumb", "index", "middle", "ring", "pinky"})
        self.assertGreater(max(x["peak_flex_px"] for x in report["finger_controls"]), 5.0)
        self.assertGreater(report["minimum_jacobian"], 0.35)
        self.assertLess(report["max_neighbor_vertex_delta_px"], 2.5)

    def test_right_bow_arm_chain_moves_wrist_and_elbow_visibly(self):
        t = DURATION / (4.0 * 1.15)
        map_x, map_y, report, bow_translation = build_right_arm_maps(1376, 768, t)
        self.assertEqual(map_x.shape, (RIGHT_ARM_ROI[3] - RIGHT_ARM_ROI[1],
                                       RIGHT_ARM_ROI[2] - RIGHT_ARM_ROI[0]))
        self.assertEqual(map_y.shape, map_x.shape)
        self.assertGreater(abs(bow_translation[0]), 25.0)
        self.assertLess(abs(bow_translation[0]), 75.0)
        self.assertGreater(report["wrist_rotation_degrees"], 2.5)
        self.assertGreater(report["minimum_jacobian"], 0.30)
        self.assertLess(report["max_neighbor_vertex_delta_px"], 3.5)

    def test_bow_is_extracted_as_a_rigid_layer_with_grip_hole(self):
        source = np.zeros((768, 1376, 4), dtype=np.uint8)
        source[:, :, :3] = (40, 50, 60)
        source[:, :, 3] = 255
        clean, bow, report = extract_bow_and_clean_plate(source)
        self.assertGreater(np.count_nonzero(bow[:, :, 3]), 1000)
        cx, cy, rx, ry = BOW_GRIP_PROTECT_ELLIPSE
        self.assertEqual(int(bow[cy, cx, 3]), 0)
        self.assertTrue(report["old_bow_path_inpainted"])
        moved = shift_bow(bow, (28.0, 5.0))
        self.assertGreater(np.count_nonzero(moved[:, :, 3]), 1000)
        self.assertEqual(clean.shape, source.shape)

    def test_alpha_composite_keeps_base_unchanged_where_overlay_is_clear(self):
        base = np.full((10, 12, 4), (30, 40, 50, 255), dtype=np.uint8)
        overlay = np.zeros_like(base)
        overlay[2:5, 3:7] = (200, 100, 50, 255)
        result = alpha_composite_rgba(base, overlay)
        self.assertTrue(np.array_equal(result[0, 0], base[0, 0]))
        self.assertTrue(np.array_equal(result[3, 4], overlay[3, 4]))

    def test_two_hand_regions_do_not_overlap(self):
        self.assertLess(LEFT_HAND_ROI[2], RIGHT_ARM_ROI[0])
        self.assertTrue(all(0 < item["peak_flex_px"] < 10
                            for item in [
                                {"peak_flex_px": math.hypot(*part["vector"])}
                                for part in LEFT_FINGER_CONTROLS
                            ]))


if __name__ == "__main__":
    unittest.main()
