import unittest
import random
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfReader
from handwriter import HandwritingGenerator


class UnicodeTextTests(unittest.TestCase):
    def test_font_support_detection_works_without_fonttools(self):
        font_path = Path(__file__).parent / "fonts" / "Better20-Regular.ttf"
        generator = HandwritingGenerator([str(font_path)])

        with patch.dict(sys.modules, {"fontTools": None}):
            self.assertTrue(generator._font_supports_character(str(font_path), "A"))

    def test_nfc_and_nfd_input_normalize_to_same_text(self):
        composed = "Ññ café"
        decomposed = "N\u0303n\u0303 cafe\u0301"

        self.assertEqual(
            HandwritingGenerator._normalize_unicode_text(composed),
            HandwritingGenerator._normalize_unicode_text(decomposed),
        )

    def test_normalization_preserves_supplementary_characters(self):
        text = "A\U0001f600 ñ"

        self.assertEqual(HandwritingGenerator._normalize_unicode_text(text), text)

    def test_nfc_and_nfd_render_identically_in_generated_pdf(self):
        font_path = Path(__file__).parent / "fonts" / "Better20-Regular.ttf"
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            rendered_images = []
            for name, text in (
                ("composed", "Ññ café"),
                ("decomposed", "N\u0303n\u0303 cafe\u0301"),
            ):
                input_path = temp_path / f"{name}.txt"
                output_path = temp_path / f"{name}.pdf"
                input_path.write_text(text, encoding="utf-8")
                generator = HandwritingGenerator(
                    [str(font_path)],
                    canvas_size=(640, 480),
                    dpi=72,
                    margins=(0.25, 0.25, 0.25, 0.25),
                )
                random.seed(1234)
                generator.convert_file_to_pdf(str(input_path), str(output_path))

                page = PdfReader(str(output_path)).pages[0]
                self.assertEqual(len(page.images), 1)
                rendered_images.append(page.images[0].image.tobytes())

        self.assertEqual(rendered_images[0], rendered_images[1])


if __name__ == "__main__":
    unittest.main()
