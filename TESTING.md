# Testing and validation

Run focused local tests:

```bash
python -m unittest test_inkform
python -m unittest test_inkform_gui
python -m unittest test_font_exports
python -m unittest test_glyph_modes test_pdf_extraction test_unicode_text
node --test web/tests/*.test.mjs
node --check web/app.mjs
python -m py_compile inkform.py inkform_gui.py validate_font.py test_inkform.py test_inkform_gui.py
```

Install pinned font tooling in a build environment:

```bash
python -m pip install -r requirements.txt -r requirements-fonts.txt
```

Scan regression tests use synthetic fixtures and local `pdftoppm` to exercise PDF import. The camera-artifact test projectively warps a generated page, adds deterministic illumination gradient and noise, applies blur, then exercises production marker detection, rectification, and cell extraction. It is a reproducible synthetic robustness check, not validation against real photographs or scans. Then create test project with at least two variants for one character, export both formats through the UI, and inspect each binary:

```bash
python validate_font.py output.ttf > ttf-validation.json
python validate_font.py output.otf > otf-validation.json
```

`font_export.py --output-dir PATH` builds synthetic fonts and validation reports in the requested directory. It refuses to overwrite existing outputs. Tests write generated fonts only inside temporary directories. Fixed font timestamps make builds byte-for-byte reproducible.

`validate_font.py` checks outline type, glyph count, cmap coverage, naming metadata, checksums, and GSUB/GPOS tags. `test_font_exports.py` verifies one-to-five outlines, `calt`, `rand`, `salt`, `ss01`–`ss04`, metadata, Unicode specimens, kerning, both formats, and reproducible builds with local HarfBuzz. `rand` remains available as an explicit optional feature but is excluded from default LangSys features, so it cannot mask default `calt`. True random selection remains renderer-dependent and unverified.

Scan tracing applies local background thresholding to reduce sensitivity to smooth lighting gradients. Synthetic tests do not establish accuracy for real camera sensors, paper texture, shadows, perspective extremes, handwriting styles, or damaged pages.

Release validation still needs OpenType Sanitizer (`ots-sanitize`) where available and broad browser, OS, and desktop-app checks. HarfBuzz test strings include `aaaaaaa`, `banana banana banana`, `bookkeeper`, `Mississippi`, `ÑñÑñÑñ`, and `Pilipinas, España, ₱1,234.50!`.

## Evidence in this workspace

The focused font and project checks ran with `/tmp/opencode/inkform-fonts/bin/python -m unittest test_font_exports test_inkform`. Playwright/Chromium validates offline PDF crop review, browser TTF/CFF OTF output, checksums, Unicode coverage, representative HarfBuzz shaping, and offline restart. OTS, Windows, macOS, other browsers, real tablet pressure, photographed scans, and full GUI acceptance remain unverified.
