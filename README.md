# Meletiq Inkform — local prototype

This repository now contains a separate desktop handwriting-font workflow alongside the original text-to-handwriting PDF application. Inkform stores local projects, captures vector strokes, creates printable templates, imports cropped scan images, manages up to five variants per character, and has FontTools-based TTF/CFF OTF export code.

This is not yet a production release. Example TTF and CFF OTF binaries now have FontTools structural and checksum reports, plus local HarfBuzz shaping checks. Real-photo scan alignment and broad platform compatibility remain unverified. See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) and [TESTING.md](TESTING.md).

## Install and run

Use Python 3.10 or newer with Tk support. Install dependencies from a local wheelhouse for offline setup, or use network access once:

```bash
python -m pip install -r requirements.txt -r requirements-fonts.txt
python inkform_gui.py
```

Original PDF renderer remains available with `python gui.py`.

The separate offline browser edition is in [`web/`](web/README.md). Serve it from a local secure origin with `python -m http.server 8000 --directory web`.

## Inkform workflow

1. Draw one sample in canvas and choose **Save variant**. Capture stores normalized x/y and optional normalized pressure; ordinary Tk events use neutral pressure because Tk exposes no standard pressure field.
2. Change character, then save more samples. The project model rejects a sixth variant.
3. Generate a one-to-five-sample A4 or Letter template. Save project afterward to retain its page and cell manifest.
4. For filled templates, choose **Review template page**, select scan file, manifest, scan-page number, and matching template-page number. Inkform renders PDF pages locally with `pdftoppm`, detects four registration marks, corrects perspective, segments known cells, and shows warnings before import. Rendering, extraction, threshold rescans, and crop tracing run in cancellable background tasks.
5. For an individual crop, choose **Import scan** and assign its Unicode character. This preserves the original image in project data. Image decoding and tracing run in a cancellable background task.
6. Inkform autosaves project and per-character editor drafts locally after edits. On startup, choose whether to recover. Save portable JSON projects or ZIP backups for user-managed copies.
7. Use **Metrics** for advance width and left/right bearings. Use **Transform** for non-destructive scale, position, and rotation. Use **Kerning** for manual character-pair spacing.
8. Export TTF or OTF. Export runs in a background thread with progress and cancellation. FontTools structural and checksum validation, plus available HarfBuzz shaping checks, have been verified; OpenType Sanitizer validation and target-application compatibility remain unverified.

Choose **Projects** to save the current project to the local library, open a saved project, or duplicate one. Deleting a library entry requires confirmation and creates a full `.inkform` backup first. Inkform blocks deletion of the open project.

Choose **Glyph library** to filter the selected character set by missing/completed status, excluded variants needing review, multiple variants, or available slots. Double-click a row or use **Open selected** to edit that character.

Template review supports out-of-order pages, manual registration-marker placement, threshold adjustment, character reassignment, rectangular crop adjustment, and candidate acceptance/rejection. Scanned variants retain source crops and support threshold-based connected-component inclusion or exclusion. This does not replace contour tracing or real-scan validation.

PDF scan rendering requires local `pdftoppm` (Poppler) in `PATH`. Normal use makes no network requests.

Autosaves use the platform's local application-data directory under `Meletiq Inkform/autosave.json`.

Schema versions 1–6 migrate to version 7. Pressure values are preserved when supplied by an input adapter; ordinary Tk events use neutral pressure. Project and template workflows run locally without network access.

The project shelf lives in the same local application-data directory under `projects/`; deletion backups live under `projects/backups/`.

The editor provides Basic Latin, Filipino, Extended Latin, and Symbols navigation packs. The **Unicode…** action accepts a pasted character, `U+` code point, or Unicode name.

Footer reports last-saved project size against the 64 MiB file limit and warns near 48 MiB. If autosave fails, closing requires explicit confirmation.

## Validation

```bash
python -m unittest test_inkform test_glyph_modes test_pdf_extraction test_unicode_text
python -m unittest test_inkform_gui
python -m unittest test_font_exports
node --test web/tests/*.test.mjs
node --check web/app.mjs
python -m py_compile inkform.py inkform_gui.py validate_font.py font_export.py test_font_exports.py test_inkform.py test_inkform_gui.py
python font_export.py --output-dir build/fonts
python validate_font.py path/to/export.ttf
python validate_font.py path/to/export.otf
```

The validator inspects table presence, cmap, outlines, glyph count, and GSUB/GPOS feature tags. `test_font_exports` shapes generated specimens with the local HarfBuzz shared library when available; it skips shaping when HarfBuzz is unavailable. Neither check substitutes for OpenType Sanitizer.

## Original PDF renderer

`gui.py` and `handwriter.py` continue to render text-extractable TXT, DOCX, and PDF input to raster-page PDFs. They are separate from Inkform font projects.

## Project notes

- [Architecture](ARCHITECTURE.md)
- [Upstream audit](UPSTREAM_AUDIT.md)
- [Implementation plan](IMPLEMENTATION_PLAN.md)
- [Testing](TESTING.md)
- [Font compatibility](FONT_COMPATIBILITY.md)
- [Known limitations](KNOWN_LIMITATIONS.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)
- [Release checklist](RELEASE_CHECKLIST.md)
- [Browser edition](web/README.md)

Example artifacts live in `examples/`: synthetic projects, printable specimen template and manifest, synthetic scan fixture, genuine TTF and CFF OTF fonts, and FontTools validation reports. The font project is not generated from a person's handwriting. Rebuild fonts and reports with `python font_export.py --output-dir build/fonts`; generated output goes in `build/fonts/`.

## Demo / Screenshots

**Interface**

![Handwriting Generator interface](gh-imgs/UI.png)

**Sample input**

![Sample input text](gh-imgs/input.png)

**Generated output**

Latest generated example: a short text-extraction test document with section headings and body paragraphs.

![Handwritten “Notes Render Sample” introducing a short document for testing text extraction and note rendering. “Morning Notes” describes the community garden opening early Saturday, volunteers watering seedlings, and labeling herb beds. “Project Update” describes the reading room’s quiet corner by the window and a small shelf for shared notebooks planned for next week. It concludes that leaving room for questions and discoveries is a good plan and asks readers to bring ideas to the next meeting.](gh-imgs/output.png)
