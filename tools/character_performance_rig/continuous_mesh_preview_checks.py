import unittest

import numpy as np
from PIL import Image

from build_continuous_mesh_preview import (
    DURATION,
    build_mesh_maps,
    deform_frame,
    prepare_sprite,
)


class ContinuousMeshPreviewTests(unittest.TestCase):
    def test_mesh_maps_are_finite_and_match_source_dimensions(self):
        width, height = 1376, 768
        map_x, map_y, report = build_mesh_maps(width, height, 0.5)
        self.assertEqual(map_x.shape, (height, width))
        self.assertEqual(map_y.shape, (height, width))
        self.assertTrue(np.isfinite(map_x).all())
        self.assertTrue(np.isfinite(map_y).all())
        self.assertGreater(report["mesh_vertices"], 500)
        self.assertEqual(report["mesh_spacing_px"], 24)

    def test_bow_wrist_has_visible_stroke_travel(self):
        width, height = 1376, 768
        rest_x, _, _ = build_mesh_maps(width, height, 0.0)
        stroke_x, _, _ = build_mesh_maps(width, height, DURATION / 12.0)
        # Bow-hand wrist pivot in the uploaded MAIN MAIN full-body playing pose.
        wrist_x, wrist_y = 681, 266
        source_shift = float(rest_x[wrist_y, wrist_x] - stroke_x[wrist_y, wrist_x])
        self.assertGreater(source_shift, 12.0)
        self.assertLess(source_shift, 40.0)

    def test_mesh_displacement_is_smooth_between_neighbouring_vertices(self):
        width, height = 1376, 768
        _, _, report = build_mesh_maps(width, height, DURATION / 12.0)
        # Adjacent control points must move smoothly; a sharp jump can create
        # visible creases even when the image is represented as one continuous plate.
        self.assertLess(report["max_neighbor_mesh_vertex_delta_px"], 7.5)
        self.assertGreater(report["max_mesh_displacement_px"], 10.0)
        # A positive Jacobian away from zero prevents local mesh foldovers.
        self.assertGreater(report["minimum_mesh_jacobian"], 0.35)

    def test_deformation_preserves_rgba_canvas_and_visible_character(self):
        height, width = 768, 1376
        source = np.zeros((height, width, 4), dtype=np.uint8)
        # A connected synthetic performer silhouette positioned at the real rig
        # control points is enough to validate the raster warp contract.
        source[80:720, 520:960] = (28, 30, 36, 255)
        source[150:330, 610:900] = (165, 105, 75, 255)
        frame, report = deform_frame(source, DURATION / 12.0)
        self.assertEqual(frame.shape, source.shape)
        self.assertEqual(frame.dtype, np.uint8)
        self.assertGreater(report["alpha_pixels"], 100000)

    def test_prepare_sprite_crops_alpha_bounds_without_distorting_aspect(self):
        source = Image.new("RGBA", (1376, 768), (0, 0, 0, 0))
        source.paste((30, 34, 42, 255), (520, 18, 954, 758))
        sprite, report = prepare_sprite(np.asarray(source, dtype=np.uint8))
        crop = report["source_crop_box_xyxy"]
        self.assertEqual(crop[0], 494)
        self.assertEqual(crop[2], 980)
        self.assertEqual(crop[1], 0)
        self.assertEqual(crop[3], 768)
        self.assertLess(abs((sprite.width / sprite.height) - (crop[2] - crop[0]) / (crop[3] - crop[1])), 0.01)


if __name__ == "__main__":
    unittest.main()
