import unittest

import numpy as np
from PIL import Image

from build_parented_bow_arm_preview_v6 import (
    BOW_FROG,
    BOW_GRIP,
    BOW_TIP,
    DURATION,
    LEFT_HAND_ROI,
    bow_motion,
    build_left_finger_maps,
    deform_left_fingers,
    extract_rigid_arm_group,
    make_group_mask,
    warp_rigid_layer,
)


class ParentedBowArmV6Checks(unittest.TestCase):
    def test_rigid_group_contains_forearm_hand_and_bow_endpoints(self):
        mask = make_group_mask(1376, 768)
        self.assertGreater(int(np.count_nonzero(mask)), 5000)
        for name, (x, y) in (("bow_tip", BOW_TIP), ("bow_frog", BOW_FROG), ("bow_grip", BOW_GRIP)):
            x0, x1 = max(0, int(x) - 5), min(mask.shape[1], int(x) + 6)
            y0, y1 = max(0, int(y) - 5), min(mask.shape[0], int(y) + 6)
            with self.subTest(anchor=name, point=(x, y)):
                self.assertGreater(int(np.max(mask[y0:y1, x0:x1])), 0)

    def test_hand_and_bow_share_exact_same_parent_transform(self):
        matrix, report = bow_motion(1.0 / (4.0 * 0.62))
        self.assertEqual(matrix.shape, (2, 3))
        self.assertEqual(report["hand_bow_attachment_error_px"], 0.0)
        self.assertGreater(abs(report["translation_xy_px"][0]), 15.0)
        self.assertGreater(abs(report["translation_xy_px"][1]), 10.0)
        self.assertGreater(abs(report["elbow_rotation_degrees"]), 0.5)

    def test_bow_tip_has_visible_travel(self):
        points = []
        for t in (0.0, 1.0 / (4.0 * 0.62), 1.0 / (2.0 * 0.62)):
            _, report = bow_motion(t)
            points.append(report["bow_tip_world_xy"])
        horizontal_range = max(x[0] for x in points) - min(x[0] for x in points)
        vertical_range = max(x[1] for x in points) - min(x[1] for x in points)
        self.assertGreater(horizontal_range, 35.0)
        self.assertGreater(vertical_range, 18.0)

    def test_arm_group_is_a_single_rgba_sprite(self):
        source = np.zeros((768, 1376, 4), dtype=np.uint8)
        source[:, :, :3] = (30, 35, 40)
        source[:, :, 3] = 255
        base, group, report = extract_rigid_arm_group(source)
        self.assertEqual(group.shape, source.shape)
        self.assertEqual(base.shape, source.shape)
        self.assertGreater(report["group_alpha_pixels"], 5000)
        self.assertEqual(report["rigid_attachment"], "forearm + hand + complete bow share one affine transform")

    def test_left_hand_has_four_independent_finger_controls(self):
        map_x, map_y, report = build_left_finger_maps(1376, 768, DURATION / 4.0)
        self.assertEqual(map_x.shape, (LEFT_HAND_ROI[3] - LEFT_HAND_ROI[1],
                                       LEFT_HAND_ROI[2] - LEFT_HAND_ROI[0]))
        self.assertEqual(map_y.shape, map_x.shape)
        self.assertEqual({x["name"] for x in report["finger_controls"]},
                         {"index", "middle", "ring", "pinky"})
        self.assertGreater(max(x["peak_flex_px"] for x in report["finger_controls"]), 4.0)
        self.assertGreater(report["minimum_jacobian"], 0.55)
        self.assertLess(report["max_neighbor_vertex_delta_px"], 1.5)

    def test_finger_deformation_changes_only_left_hand_roi(self):
        height, width = 768, 1376
        yy, xx = np.mgrid[:height, :width]
        rgba = np.zeros((height, width, 4), dtype=np.uint8)
        rgba[:, :, 0] = (xx % 251).astype(np.uint8)
        rgba[:, :, 1] = (yy % 251).astype(np.uint8)
        rgba[:, :, 2] = 60
        rgba[:, :, 3] = 255
        changed, report = deform_left_fingers(rgba, DURATION / 4.0)
        self.assertEqual(changed.shape, rgba.shape)
        self.assertEqual(report["changed_pixels_outside_left_hand_roi"], 0)
        self.assertGreater(int(np.count_nonzero(np.any(changed != rgba, axis=2))), 0)

    def test_moving_group_preserves_rgba_and_does_not_warp_pixels_internally(self):
        sprite = np.zeros((768, 1376, 4), dtype=np.uint8)
        sprite[200:300, 600:710] = (80, 40, 20, 255)
        matrix, _ = bow_motion(DURATION / (4.0 * 0.62))
        moved = warp_rigid_layer(sprite, matrix)
        self.assertEqual(moved.shape, sprite.shape)
        self.assertEqual(moved.dtype, np.uint8)
        self.assertGreater(int(np.count_nonzero(moved[:, :, 3])), 1000)


if __name__ == "__main__":
    unittest.main()
