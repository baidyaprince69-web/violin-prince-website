import unittest

import numpy as np
from PIL import Image

from build_continuous_mesh_preview_v3 import (
    DURATION,
    build_mesh_maps,
    deform_frame,
    prepare_sprite,
)


class ContinuousMeshV3Checks(unittest.TestCase):
    def test_mesh_maps_are_finite_and_use_finer_control_mesh(self):
        width, height = 1376, 768
        map_x, map_y, report = build_mesh_maps(width, height, 0.5)
        self.assertEqual(map_x.shape, (height, width))
        self.assertEqual(map_y.shape, (height, width))
        self.assertTrue(np.isfinite(map_x).all())
        self.assertTrue(np.isfinite(map_y).all())
        self.assertGreater(report["mesh_vertices"], 3000)
        self.assertEqual(report["mesh_spacing_px"], 16)

    def test_bow_wrist_has_clear_diagonal_stroke_travel(self):
        width, height = 1376, 768
        rest_x, rest_y, _ = build_mesh_maps(width, height, 0.0)
        stroke_x, stroke_y, _ = build_mesh_maps(width, height, DURATION / 12.0)
        wrist_x, wrist_y = 681, 266
        horizontal_shift = float(rest_x[wrist_y, wrist_x] - stroke_x[wrist_y, wrist_x])
        vertical_shift = float(rest_y[wrist_y, wrist_x] - stroke_y[wrist_y, wrist_x])
        self.assertGreater(abs(horizontal_shift), 40.0)
        self.assertLess(abs(horizontal_shift), 90.0)
        self.assertGreater(abs(vertical_shift), 10.0)
        self.assertLess(abs(vertical_shift), 35.0)

    def test_mesh_is_smooth_and_has_no_local_foldover(self):
        _, _, report = build_mesh_maps(1376, 768, DURATION / 12.0)
        self.assertLess(report["max_neighbor_mesh_vertex_delta_px"], 7.5)
        self.assertGreater(report["max_mesh_displacement_px"], 20.0)
        self.assertGreater(report["minimum_mesh_jacobian"], 0.25)

    def test_deformation_preserves_rgba_canvas_and_visible_character(self):
        height, width = 768, 1376
        source = np.zeros((height, width, 4), dtype=np.uint8)
        source[80:720, 520:960] = (28, 30, 36, 255)
        source[150:330, 610:900] = (165, 105, 75, 255)
        frame, report = deform_frame(source, DURATION / 12.0)
        self.assertEqual(frame.shape, source.shape)
        self.assertEqual(frame.dtype, np.uint8)
        self.assertGreater(report["alpha_pixels"], 100000)

    def test_sprite_crop_preserves_aspect_ratio(self):
        source = Image.new("RGBA", (1376, 768), (0, 0, 0, 0))
        source.paste((30, 34, 42, 255), (520, 18, 954, 758))
        sprite, report = prepare_sprite(np.asarray(source, dtype=np.uint8))
        left, top, right, bottom = report["source_crop_box_xyxy"]
        expected_ratio = (right - left) / (bottom - top)
        self.assertLess(abs((sprite.width / sprite.height) - expected_ratio), 0.01)


if __name__ == "__main__":
    unittest.main()
