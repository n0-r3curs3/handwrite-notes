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

    def test_layout_spacing_is_preserved_and_wrapped_rows_are_joined(self):
        class Page:
            def extract_text(self, **kwargs):
                self.kwargs = kwargs
                return "Words from pypdf\ncontinue on this row"

        page = Page()
        self.assertEqual(
            self._extract(page),
            "Words from pypdf continue on this row",
        )
        self.assertEqual(page.kwargs, {"extraction_mode": "layout"})

    def test_blank_layout_rows_remain_paragraph_breaks(self):
        class Page:
            def extract_text(self, **kwargs):
                return "First wrapped\nparagraph\n\nSecond paragraph"

        self.assertEqual(
            self._extract(Page()),
            "First wrapped paragraph\n\nSecond paragraph",
        )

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
        self.assertEqual(self._extract(page), "Older extraction keeps its words")
        self.assertEqual(page.calls, 2)


if __name__ == "__main__":
    unittest.main()
