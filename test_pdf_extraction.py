import sys
import types
import unittest
from unittest.mock import patch

from handwriter import HandwritingGenerator


class PdfExtractionTests(unittest.TestCase):
    def _extract(self, page):
        reader = types.SimpleNamespace(pages=[page])
        with patch.dict(sys.modules, {"pypdf": types.SimpleNamespace(PdfReader=lambda path: reader)}):
            return HandwritingGenerator([])._extract_text_from_pdf("input.pdf")

    def test_title_and_body_on_adjacent_layout_rows_stay_separate(self):
        class Page:
            def extract_text(self, **kwargs):
                self.kwargs = kwargs
                return "Morning Notes\nHere is the body text."

        page = Page()
        self.assertEqual(
            self._extract(page),
            "Morning Notes\nHere is the body text.",
        )
        self.assertEqual(page.kwargs, {"extraction_mode": "layout"})

    def test_wrapped_body_rows_remain_separate(self):
        class Page:
            def extract_text(self, **kwargs):
                return "Words from pypdf\ncontinue on this row"

        self.assertEqual(
            self._extract(Page()),
            "Words from pypdf\ncontinue on this row",
        )

    def test_blank_layout_rows_remain_paragraph_breaks(self):
        class Page:
            def extract_text(self, **kwargs):
                return "First wrapped\nparagraph\n\n\nSecond paragraph"

        self.assertEqual(
            self._extract(Page()),
            "First wrapped\nparagraph\n\nSecond paragraph",
        )

    def test_page_text_is_separated(self):
        class Page:
            def __init__(self, text):
                self.text = text

            def extract_text(self, **kwargs):
                return self.text

        reader = types.SimpleNamespace(
            pages=[Page("Morning Notes"), Page("Project Update")]
        )
        with patch.dict(sys.modules, {"pypdf": types.SimpleNamespace(PdfReader=lambda path: reader)}):
            text = HandwritingGenerator([])._extract_text_from_pdf("input.pdf")
        self.assertEqual(text, "Morning Notes\n\nProject Update")

    def test_older_pypdf_without_layout_mode_falls_back_safely(self):
        class Page:
            def __init__(self):
                self.calls = 0

            def extract_text(self, **kwargs):
                self.calls += 1
                if kwargs:
                    raise TypeError("unexpected keyword argument")
                return "Older extraction\nkeeps its words"

        page = Page()
        self.assertEqual(self._extract(page), "Older extraction\nkeeps its words")
        self.assertEqual(page.calls, 2)


if __name__ == "__main__":
    unittest.main()
