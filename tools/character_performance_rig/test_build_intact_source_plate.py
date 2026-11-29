import unittest

import numpy as np
from PIL import Image

from build_intact_source_plate import extract_character


class IntactSourcePlateTests(unittest.TestCase):
    def test_removes_only_border_connected_checkerboard_pixels(self):
        height, width, tile = 48, 64, 8
        rgb = np.zeros((height, width, 3), dtype=np.uint8)
        for y in range(height):
            for x in range(width):
                shade = 248 if ((x // tile) + (y // tile)) % 2 == 0 else 205
                rgb[y, x] = (shade, shade, shade)

        # An enclosed character silhouette with dark outline and warm face/clothes.
        rgb[8:42, 18:46] = (25, 25, 29)
        rgb[12:27, 24:40] = (188, 112, 76)
        rgb[28:39, 22:42] = (36, 38, 44)
        # A neutral eye highlight enclosed inside the silhouette must survive.
        rgb[16:18, 31:34] = (250, 250, 250)

        output, report = extract_character(Image.fromarray(rgb, mode="RGB"))
        pixels = np.asarray(output)
        self.assertEqual(report["method"], "border_connected_neutral_checkerboard_removal")
        self.assertTrue(np.all(pixels[0, 0, 3] == 0))
        self.assertTrue(np.all(pixels[47, 63, 3] == 0))
        self.assertEqual(int(pixels[14, 30, 3]), 255)
        self.assertEqual(int(pixels[16, 32, 3]), 255)
        self.assertEqual(int(pixels[30, 30, 3]), 255)
        self.assertEqual(output.size, (width, height))

    def test_preserves_existing_real_alpha_without_resegmenting(self):
        rgba = np.zeros((24, 32, 4), dtype=np.uint8)
        rgba[:, :, :3] = (220, 220, 220)
        rgba[:, :, 3] = 0
        rgba[5:20, 7:25] = (30, 32, 38, 255)
        rgba[8:10, 10:12] = (250, 250, 250, 120)

        output, report = extract_character(Image.fromarray(rgba, mode="RGBA"))
        pixels = np.asarray(output)
        self.assertEqual(report["method"], "preserved_existing_alpha")
        self.assertEqual(int(pixels[0, 0, 3]), 0)
        self.assertEqual(int(pixels[8, 10, 3]), 120)
        self.assertEqual(int(pixels[12, 12, 3]), 255)

    def test_output_is_not_declared_production_approved(self):
        rgb = np.full((40, 40, 3), 220, dtype=np.uint8)
        rgb[8:32, 10:30] = (32, 35, 40)
        _, report = extract_character(Image.fromarray(rgb, mode="RGB"))
        self.assertFalse(report["production_approved"])
        self.assertIn(report["status"], {
            "review_candidate",
            "manual_background_review_required",
        })


if __name__ == "__main__":
    unittest.main()
