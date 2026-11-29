import unittest

import numpy as np

from build_hand_only_mesh_preview_v4 import (
    DURATION,
    HAND_ROI,
    build_hand_maps,
    deform_hand_only,
)


class HandOnlyMeshV4Checks(unittest.TestCase):
    def test_local_mesh_is_fine_and_stays_inside_hand_region(self):
        map_x, map_y, report = build_hand_maps(1376, 768, DURATION / 8)
        self.assertEqual(map_x.shape, (HAND_ROI[3] - HAND_ROI[1], HAND_ROI[2] - HAND_ROI[0]))
        self.assertEqual(map_y.shape, map_x.shape)
        self.assertGreater(report["mesh_vertices"], 700)
        self.assertEqual(report["mesh_spacing_px"], 4)

    def test_every_pixel_outside_the_hand_region_is_unchanged(self):
        height, width = 768, 1376
        yy, xx = np.mgrid[:height, :width]
        source = np.zeros((height, width, 4), dtype=np.uint8)
        source[:, :, 0] = (xx % 200).astype(np.uint8)
        source[:, :, 1] = (yy % 200).astype(np.uint8)
        source[:, :, 2] = ((xx + yy) % 200).astype(np.uint8)
        source[:, :, 3] = 255

        frame, report = deform_hand_only(source, DURATION / 8)
        left, top, right, bottom = HAND_ROI
        outside = np.ones((height, width), dtype=bool)
        outside[top:bottom, left:right] = False
        changed = np.any(frame != source, axis=2)

        self.assertFalse(np.any(changed[outside]))
        self.assertTrue(report["outside_roi_pixel_identity"])
        self.assertEqual(report["changed_pixels_outside_hand_roi"], 0)
        self.assertGreater(report["changed_pixels_inside_hand_roi"], 0)

    def test_local_mesh_is_smooth_and_does_not_fold_over(self):
        _, _, report = build_hand_maps(1376, 768, DURATION / 8)
        self.assertLess(report["max_neighbor_vertex_delta_px"], 1.5)
        self.assertGreater(report["minimum_jacobian"], 0.70)

    def test_fingers_have_separate_small_flex_controls(self):
        _, _, report = build_hand_maps(1376, 768, DURATION / 8)
        names = {item["name"] for item in report["finger_controls"]}
        self.assertEqual(names, {"thumb", "index", "middle", "ring"})
        self.assertTrue(all(0 < item["peak_translation_px"] < 4 for item in report["finger_controls"]))

    def test_bow_remains_protected_while_hand_region_is_deformed(self):
        height, width = 768, 1376
        source = np.zeros((height, width, 4), dtype=np.uint8)
        yy, xx = np.mgrid[:height, :width]
        source[:, :, 0] = (xx % 255).astype(np.uint8)
        source[:, :, 1] = (yy % 255).astype(np.uint8)
        source[:, :, 2] = 40
        source[:, :, 3] = 255
        _, report = deform_hand_only(source, DURATION / 8)
        self.assertTrue(report["bow_shaft_protected"])


if __name__ == "__main__":
    unittest.main()
