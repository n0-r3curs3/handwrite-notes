# Known Limitations

The original application is a local Tkinter renderer for raster-image PDFs. Inkform now adds a separate, incomplete handwriting-font workflow; it is not yet a production-ready font generator.

## Current behavior

- Input is UTF-8 text, DOCX paragraphs/lists, or text-extractable PDF content.
- Output is a multipage PDF made from rasterized pages.
- NFC normalization is applied before layout and drawing. Composed and decomposed Latin accents render identically in the regression test.
- Original PDF renderer selects local TTFs; separate Inkform compiler emits structurally validated synthetic TTF/CFF OTF examples.
- Existing glyph-alternate handling can draw alternates from selected font tables when optional FontTools and FreeType dependencies and compatible font features are available.

## Not implemented

- Digital handwriting capture and editable glyph strokes exist in the Inkform desktop UI; detailed glyph editing remains incomplete.
- Printable templates, cropped-image import, PDF rendering, marker-based perspective correction, fixed-grid cell segmentation, and extraction review exist. A synthetic camera-artifact regression exercises perspective warp, illumination gradient, deterministic noise, blur, marker detection, rectification, and cell extraction. Real photographed scans remain untested.
- Versioned JSON projects, ZIP backup/restore, a local project shelf with duplicate/open/delete and backup-before-delete, filterable glyph-library status, five-variant validation, visual slots, variant management, atomic autosave/recovery, schema migrations, and last-saved-size warnings exist. The project shelf has no search/filter or sorting controls; advanced metrics and broader overwrite workflow remain incomplete.
- FontTools TTF/CFF OTF compilation emits designer, copyright, version, license, and family/style naming metadata. Checked examples include `calt`, `rand`, `salt`, `ss01`–`ss04`, and manual GPOS `kern`; background export progress/cancellation is implemented.
- OpenType Sanitizer validation remains unavailable. FontTools/HarfBuzz checks cover generated examples only, not every user project or target application.
- A browser PWA shell, service-worker asset cache, IndexedDB project shelf, JSON import/export, pointer/keyboard drawing, raster/PDF scan review, printable templates, browser font compilation, and HarfBuzz shaping checks are implemented in `web/`. Playwright/Chromium covers PDF crop import, TTF/CFF OTF generation, and offline cache restart; other browsers and platforms remain unverified.
- Synthetic example project, genuine TTF/CFF OTF exports, FontTools reports, and HarfBuzz regression tests are supplied. No user handwriting is included.

The PDF renderer does not provide font-generation capabilities. Inkform uses a separate local architecture. Synthetic example binaries pass FontTools structural checks and HarfBuzz shaping tests; arbitrary projects and target platforms still require validation.

## Unicode and rendering caveats

- NFC canonicalizes canonically equivalent input, but rendering still depends on the chosen font's character coverage.
- Unsupported characters may use a system-font fallback. That fallback varies by operating system and may also lack the requested character.
- Complex-script shaping is not implemented or validated.
- PDFs contain raster page images, not selectable text or embedded generated fonts.
- Scanned/image-only PDFs do not provide extractable text and are not OCR-processed.
- Alternate glyph selection, when available, is applied during this PDF rendering workflow. It is not contextual OpenType behavior in a generated font.

## Verification boundary

The Unicode regression inspects raster output from the original PDF renderer. Inkform tests cover synthetic template PDF rendering, 2°/90°/180° marker correction, camera-like synthetic perspective/gradient/noise/blur, cell extraction, and multipage mapping. FontTools validates checked-in synthetic binaries, and HarfBuzz verifies GSUB/GPOS behavior locally. Synthetic image fixtures are not evidence of real-scan accuracy. No real photographed scan, GUI end-to-end, OTS sanitization, installation, or offline-distribution test has passed.

## Inkform implementation boundary

- Digital input stores normalized x/y polylines and optional normalized pressure. Pressure changes drawn-outline width when an event supplies `pressure`; ordinary Tk events lack a standard pressure field, so hardware pressure capture is not implemented or verified.
- Per-variant advance width, left/right bearings, and non-destructive scale/position/rotation controls exist in schema v7. Export applies transforms and nominal side-bearing width; exact metrics and GPOS remain unverified in generated binaries.
- Checked-in synthetic TTF/CFF OTF binaries pass FontTools structural and table-checksum checks. HarfBuzz verifies `calt`, `rand`, `salt`, `ss01`–`ss04`, and `kern` behavior on these examples; other projects remain unverified.
- `calt` deterministically selects differing variants across adjacent repeated letters and when a multi-variant letter follows a different mapped character. `rand` remains an explicit optional feature but is excluded from default LangSys features, so it does not mask `calt` during default shaping. True random selection remains renderer-dependent and unverified. `ss01`–`ss04` expose alternate slots when available.
- Scan import supports individual crops and explicit mapping of rendered PDF/image pages to template pages. It uses row-run contours and preserves source crops. A rectangular crop editor and connected-component include/exclude review now support scanned variants; no real-photo validation exists.
- Browser PDF review supports local PDF.js page rendering and manual crop/character assignment. It does not detect registration markers, rectify perspective, auto-map template cells, or perform connected-component editing. Raster tracing uses row-run contours.
- Browser font export uses pinned local Pyodide/FontTools and HarfBuzz WASM. Browser tests validate real TrueType/CFF outlines, checksums, GSUB shaping, and offline cache use; target applications, Firefox/Safari, and complex scripts remain unverified.
- Template manifests drive four-marker perspective mapping and known-cell extraction. Four marker sizes distinguish page rotation; manual marker placement, threshold adjustment, crop adjustment, and component review are available. Automatic page-ID reading, page-level segmentation edits, and advanced contour editing remain incomplete.
- Scan tracing uses local background thresholding to reduce sensitivity to smooth illumination gradients. Camera sensor noise, paper texture, shadows, extreme perspective, diverse handwriting, and damaged pages lack real-image validation.
- Basic Latin, Filipino, Extended Latin, and Symbols navigation packs exist, with pasted-character, Unicode-name, and `U+` code-point entry. The model stores one Unicode code point per entry; supplementary characters are accepted, but shaping coverage is not validated.
- No complex-script shaping or native desktop tablet-pressure bridge exists. Desktop scan/PDF rendering, template extraction, rescan, crop tracing, and font export use cancellable background threads. Image decode and individual tracing calls only check cancellation before and after each operation. The browser edition uses Pointer Events and records pen pressure when reported; browser behavior is unverified. Stroke undo/redo retains at most 100 desktop editor snapshots.
- Two Tk smoke tests cover crop selection, drawing, character-pack navigation, per-character drafts, undo/redo, and autosave recovery. Full interactive GUI acceptance and export pipeline remain unverified. `TESTING.md` records checks and required release validation.
