import unittest

from PIL import Image, ImageDraw

from studio.layout_project import fit_reference, reference_trim


class ReferenceTrimTests(unittest.TestCase):
    def test_preserve_fractionally_exported_circle_pixels_and_choose_fainter_side(self):
        for w, h in ((241, 241), (241, 240), (240, 241)):
            for left, top in ((0, 0), (1, 1), (1, 0), (0, 1)):
                image = Image.new("RGBA", (w, h))
                draw = ImageDraw.Draw(image)
                draw.ellipse((1, 1, w - 2, h - 2), fill="#123456")
                draw.point((0, 120), (0, 0, 0, 64 if left else 255))
                draw.point((w - 1, 120), (0, 0, 0, 255 if left else 64))
                draw.point((120, 0), (0, 0, 0, 64 if top else 255))
                draw.point((120, h - 1), (0, 0, 0, 255 if top else 64))
                draw.line((35, 102, 197, 102), fill="white")
                dx, dy = left * (w - 240), top * (h - 240)
                result = fit_reference(image, (240, 240))
                self.assertEqual(result.tobytes(), image.crop((dx, dy, 240 + dx, 240 + dy)).tobytes())
                self.assertEqual(image.size, (w, h))

    def test_ordinary_designs_use_existing_fit(self):
        for size in ((241, 241), (480, 480), (200, 240), (239, 240)):
            image = Image.new("RGBA", size, "red")
            self.assertIsNone(reference_trim(image, (240, 240)))
        image = Image.new("RGBA", (241, 241))
        ImageDraw.Draw(image).rounded_rectangle((0, 0, 240, 240), radius=14, fill="red")
        self.assertIsNone(reference_trim(image, (240, 240)))
        self.assertIs(fit_reference(image, image.size), image)
