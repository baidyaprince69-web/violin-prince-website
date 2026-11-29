import unittest
from PIL import Image

from calibrate_performance_pivots import map_pivot_to_canvas, rotate_point_expanded


class PivotCalibrationTests(unittest.TestCase):
    def test_unrotated_identity_fit_maps_source_pivot_to_canvas(self):
        image = Image.new("RGBA", (100, 80), (20, 20, 20, 255))
        result = map_pivot_to_canvas(
            source_image=image,
            source_pivot={"x": 25, "y": 30},
            target_box=[10, 20, 100, 80],
            actual_box=[10, 20, 100, 80],
        )
        self.assertAlmostEqual(result["canvas_pivot"]["x"], 35.0, places=4)
        self.assertAlmostEqual(result["canvas_pivot"]["y"], 50.0, places=4)

    def test_crop_and_alpha_trim_offsets_are_applied(self):
        image = Image.new("RGBA", (100, 80), (0, 0, 0, 0))
        for y in range(10, 70):
            for x in range(20, 90):
                image.putpixel((x, y), (20, 20, 20, 255))
        result = map_pivot_to_canvas(
            source_image=image,
            source_pivot={"x": 40, "y": 30},
            target_box=[0, 0, 100, 80],
            actual_box=[100, 200, 70, 60],
            source_crop_box=[10, 0, 100, 80],
            stretch=False,
        )
        self.assertAlmostEqual(result["canvas_pivot"]["x"], 120.0, places=4)
        self.assertAlmostEqual(result["canvas_pivot"]["y"], 220.0, places=4)
        self.assertEqual(result["source_alpha_crop_offset"], [20, 10])

    def test_expanded_right_angle_rotation_has_expected_geometry(self):
        mapped = rotate_point_expanded(
            (5.0, 10.0), (40, 20), (20, 40), -90
        )
        self.assertAlmostEqual(mapped[0], 10.0, places=4)
        self.assertAlmostEqual(mapped[1], 5.0, places=4)

    def test_stretch_fit_uses_separate_horizontal_and_vertical_scales(self):
        image = Image.new("RGBA", (40, 20), (20, 20, 20, 255))
        result = map_pivot_to_canvas(
            source_image=image,
            source_pivot={"x": 20, "y": 10},
            target_box=[0, 0, 80, 60],
            actual_box=[0, 0, 80, 60],
            stretch=True,
        )
        self.assertAlmostEqual(result["canvas_pivot"]["x"], 40.0, places=4)
        self.assertAlmostEqual(result["canvas_pivot"]["y"], 30.0, places=4)


if __name__ == "__main__":
    unittest.main()
