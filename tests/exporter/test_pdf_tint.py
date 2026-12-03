import tempfile
import unittest
from pathlib import Path

import pymupdf
from PIL import Image, ImageChops

from prox_local_core.tinting import (
    DEFAULT_PRESET,
    DEFAULT_PRESET_NAME,
    apply_tint_to_pdf,
    cmyk_to_rgb,
    tint_preview_image,
    tinted_pdf_filename,
)


class PdfTintTests(unittest.TestCase):
    def test_cmyk_conversion_and_filename(self):
        self.assertEqual(cmyk_to_rgb(0, 0, 0, 0), (255, 255, 255))
        self.assertEqual(cmyk_to_rgb(100, 100, 100, 100), (0, 0, 0))
        self.assertEqual(
            tinted_pdf_filename("deck.pdf", 19, 29, 53, 13, 19),
            "deck_C19_M29_Y53_K13_Opacity19pct.pdf",
        )
        self.assertEqual(DEFAULT_PRESET_NAME, "Pokemon TCG tint 1")
        self.assertEqual(DEFAULT_PRESET["Opacity"], 19)

    def test_preview_uses_export_tint_color_opacity_and_optional_footer(self):
        source = Image.new("RGB", (20, 20), (0, 0, 0))
        tinted = tint_preview_image(
            source,
            cyan=0,
            magenta=100,
            yellow=100,
            black=0,
            opacity=0.5,
            dpi=72,
            print_values=False,
        )
        self.assertEqual(tinted.getpixel((10, 10)), (127, 0, 0))
        self.assertEqual(source.getpixel((10, 10)), (0, 0, 0))

        page = Image.new("RGB", (400, 600), "white")
        with_footer = tint_preview_image(
            page,
            cyan=0,
            magenta=0,
            yellow=0,
            black=0,
            opacity=0,
            dpi=72,
            print_values=True,
        )
        footer_bounds = ImageChops.difference(page, with_footer).getbbox()
        self.assertIsNotNone(footer_bounds)
        self.assertGreater(footer_bounds[1], 520)

    def test_tinted_pdf_preserves_pdf_text_and_adds_overlay(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.pdf"
            output = Path(directory) / "tinted.pdf"
            document = pymupdf.open()
            page = document.new_page(width=220, height=320)
            page.insert_text((24, 40), "Card artwork")
            document.save(source)
            document.close()

            apply_tint_to_pdf(
                source,
                output,
                cyan=20,
                magenta=10,
                yellow=5,
                black=0,
                opacity=0.2,
                print_values=True,
            )

            tinted = pymupdf.open(output)
            try:
                self.assertEqual(tinted.page_count, 1)
                self.assertIn("Card artwork", tinted[0].get_text())
                self.assertIn("Cyan: 20%", tinted[0].get_text())
                self.assertTrue(tinted[0].get_drawings())
            finally:
                tinted.close()

    def test_rejects_out_of_range_tint_values(self):
        with self.assertRaisesRegex(ValueError, "CMYK values"):
            apply_tint_to_pdf("missing.pdf", "output.pdf", cyan=101)
        with self.assertRaisesRegex(ValueError, "Opacity"):
            apply_tint_to_pdf("missing.pdf", "output.pdf", opacity=1.1)


if __name__ == "__main__":
    unittest.main()
