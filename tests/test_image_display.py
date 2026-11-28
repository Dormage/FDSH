import unittest

from image_display import DisplayError, prepare_display

try:
    from PIL import Image
except ImportError:
    Image = None


def pixels(image):
    return [image.getpixel((x, y)) for y in range(image.height) for x in range(image.width)]


@unittest.skipUnless(Image is not None, "Pillow is required to prepare image evidence")
class ImageDisplayTests(unittest.TestCase):
    def test_binary_zero_one_becomes_visible_without_altering_source(self):
        source = Image.new("L", (2, 1))
        source.putdata([0, 1])
        shown, meta = prepare_display(source, "mask")
        self.assertEqual(pixels(shown), [(0, 0, 0), (255, 255, 255)])
        self.assertEqual(pixels(source), [0, 1])
        self.assertEqual(meta["transform"], "binary_0_1_to_black_white")

    def test_binary_zero_255_and_rgb_grayscale_are_explicit(self):
        for mode in ("L", "RGB"):
            source = Image.new("L", (2, 1))
            source.putdata([0, 255])
            source = source.convert(mode)
            shown, meta = prepare_display(source, "mask")
            self.assertEqual(pixels(shown), [(0, 0, 0), (255, 255, 255)])
            self.assertEqual(meta["transform"], "binary_0_255_to_black_white")

    def test_multiclass_needs_complete_explicit_palette(self):
        source = Image.new("L", (3, 1))
        source.putdata([0, 1, 2])
        with self.assertRaisesRegex(DisplayError, "explicit"):
            prepare_display(source, "mask")
        with self.assertRaisesRegex(DisplayError, "every observed label"):
            prepare_display(source, "mask", {0: [0, 0, 0], 1: [255, 0, 0]})
        shown, meta = prepare_display(source, "mask", {"0": [0, 0, 0], "1": [255, 100, 0], "2": [0, 255, 255]})
        self.assertEqual(pixels(shown), [(0, 0, 0), (255, 100, 0), (0, 255, 255)])
        self.assertEqual(meta["semantic_class_labels"], "not_inferred")

    def test_palette_indices_are_not_replaced_with_palette_luminance(self):
        source = Image.new("P", (2, 1))
        source.putpalette([255, 0, 0, 0, 0, 255] + [0] * 762)
        source.putdata([0, 1])
        shown, meta = prepare_display(source, "mask")
        self.assertEqual(pixels(shown), [(0, 0, 0), (255, 255, 255)])
        self.assertEqual(meta["observed_labels"], [0, 1])

    def test_intentional_rgb_mask_colors_are_preserved(self):
        source = Image.new("RGB", (1, 1), (10, 200, 30))
        shown, meta = prepare_display(source, "mask")
        self.assertEqual(shown.getpixel((0, 0)), (10, 200, 30))
        self.assertEqual(meta["transform"], "preserve_rgb_mask_palette")
        with self.assertRaises(DisplayError):
            prepare_display(source, "mask", {0: [0, 0, 0]})

    def test_raw_grayscale_is_not_mistaken_for_a_mask(self):
        source = Image.new("L", (2, 1))
        source.putdata([0, 1])
        shown, meta = prepare_display(source, "raw")
        self.assertEqual(pixels(shown), [(0, 0, 0), (1, 1, 1)])
        self.assertNotIn("palette", meta)

    def test_high_bit_and_float_sources_require_explicit_conversion(self):
        for mode in ("I;16", "I", "F"):
            with self.subTest(mode=mode), self.assertRaisesRegex(DisplayError, "explicit calibrated"):
                prepare_display(Image.new(mode, (1, 1)), "raw")

    def test_transparency_is_not_silently_dropped(self):
        for kind in ("raw", "mask", "overlay"):
            with self.subTest(kind=kind), self.assertRaisesRegex(DisplayError, "compositing"):
                prepare_display(Image.new("RGBA", (1, 1), (255, 0, 0, 0)), kind)
        shown, meta = prepare_display(Image.new("RGBA", (1, 1), (255, 0, 0, 255)), "overlay")
        self.assertEqual(shown.getpixel((0, 0)), (255, 0, 0))
        self.assertEqual(meta["source_mode"], "RGBA")

    def test_invalid_palette_values_rejected(self):
        source = Image.new("L", (1, 1), 0)
        for palette in ({0: [True, 0, 0]}, {0: [0, 0, 256]}, {0: [0, 0]},
                        {0: [0, 0, 0], "0": [1, 1, 1]}, {"unknown": [0, 0, 0]}):
            with self.subTest(palette=palette), self.assertRaises(DisplayError):
                prepare_display(source, "mask", palette)


if __name__ == "__main__":
    unittest.main()
