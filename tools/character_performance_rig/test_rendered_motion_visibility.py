import unittest
from PIL import Image

from verify_rendered_motion_visibility import compare_roi_frames


class RenderedMotionVisibilityTests(unittest.TestCase):
    def test_visible_change_inside_character_roi_passes(self):
        first = Image.new("RGB", (100, 100), (0, 0, 0))
        second = first.copy()
        for y in range(20, 40):
            for x in range(20, 40):
                second.putpixel((x, y), (255, 255, 255))
        result = compare_roi_frames(first, second, [10, 10, 90, 90])
        self.assertGreater(result["changed_pixel_fraction"], 0.0003)

    def test_static_roi_has_zero_motion(self):
        first = Image.new("RGB", (100, 100), (24, 24, 24))
        result = compare_roi_frames(first, first.copy(), [10, 10, 90, 90])
        self.assertEqual(result["changed_pixel_fraction"], 0.0)
        self.assertEqual(result["mean_absolute_difference"], 0.0)

    def test_change_outside_roi_is_not_counted(self):
        first = Image.new("RGB", (100, 100), (0, 0, 0))
        second = first.copy()
        second.putpixel((5, 5), (255, 255, 255))
        result = compare_roi_frames(first, second, [10, 10, 90, 90])
        self.assertEqual(result["changed_pixels"], 0)

    def test_invalid_roi_is_rejected(self):
        image = Image.new("RGB", (100, 100), (0, 0, 0))
        with self.assertRaises(ValueError):
            compare_roi_frames(image, image.copy(), [90, 90, 110, 110])

    def test_different_frame_sizes_are_rejected(self):
        first = Image.new("RGB", (100, 100), (0, 0, 0))
        second = Image.new("RGB", (90, 100), (0, 0, 0))
        with self.assertRaises(ValueError):
            compare_roi_frames(first, second, [0, 0, 80, 80])


if __name__ == "__main__":
    unittest.main()
