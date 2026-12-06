import sys
import types
import unittest
from unittest.mock import patch

from handwriter import HandwritingGenerator


class GlyphModeTests(unittest.TestCase):
    def setUp(self):
        self.generator = HandwritingGenerator(["first.ttf", "second.ttf"])
        self.generator.fallback_font_path = "fallback.ttf"
        self.generator.config = {"font_size_sigma": 0}
        self.generator.base_font_size = 20

    def _font_for(self, mode, supported):
        class Font:
            def __init__(self, path, size):
                self.path = path
                self.size = size

        self.generator._font_supports_character = lambda path, char: supported.get(path, False)
        with patch("handwriter.ImageFont.truetype", side_effect=Font):
            return self.generator._get_random_font("x", mode)

    def test_glyph_only_uses_first_font_that_supports_character(self):
        font = self._font_for(
            "glyph_only",
            {"first.ttf": False, "second.ttf": True, "fallback.ttf": True},
        )
        self.assertEqual(font.path, "second.ttf")

    def test_font_only_randomizes_among_fonts_that_support_character(self):
        with patch("handwriter.random.choice", side_effect=lambda values: values[-1]):
            font = self._font_for(
                "font_only",
                {"first.ttf": True, "second.ttf": True},
            )
        self.assertEqual(font.path, "second.ttf")

    def test_both_uses_fallback_when_no_selected_font_supports_character(self):
        font = self._font_for(
            "both",
            {"first.ttf": False, "second.ttf": False, "fallback.ttf": True},
        )
        self.assertEqual(font.path, "fallback.ttf")

    def test_missing_freetype_disables_alternate_rendering_without_failure(self):
        with patch.dict(sys.modules, {"freetype": None}):
            self.assertIsNone(
                self.generator._render_alternate_glyph("font.ttf", 1, 20)
            )

    def test_invalid_mode_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "glyph_mode"):
            HandwritingGenerator([], glyph_mode="unknown")


if __name__ == "__main__":
    unittest.main()
