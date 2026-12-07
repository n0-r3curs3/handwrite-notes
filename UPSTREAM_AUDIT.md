# Upstream audit

Audit date: 2026-12-06. This is a local source-tree audit; no network retrieval was performed.

## Primary reference: fontsketch

The repository contains no fontsketch source, commit SHA, license copy, or imported modules. Network access was not used, so upstream availability, current commit, licensing, tests, and capabilities remain unverified. No upstream code is claimed as reused.

## Secondary and optional references

`hw2font`, Jitter, OpenType Sanitizer, and perfect-freehand were not fetched or executed for this audit. Their implementation details and licenses have not been independently reviewed. FontTools and HarfBuzz were later used from an isolated local environment for synthetic font validation; no upstream source code was fetched.

## Workspace baseline

Before Inkform additions, tracked application was a Tkinter/Pillow text-to-raster-PDF renderer. It had no project model, glyph capture, template import, or font compiler. Existing Unicode NFC and PDF rendering tests cover that original behavior only.

## Classification

| Requirement | Status and evidence |
| --- | --- |
| Existing PDF text rendering | Implemented; existing unit tests cover extraction and NFC raster equivalence. |
| Digital vector-stroke capture | Implemented in `inkform_gui.py`; automated GUI/device testing not run. |
| Project serialization and five-slot validation | Implemented in `inkform.py`; `test_inkform.py` verifies save, restore, and sixth-variant rejection. |
| Template PDF generation | Implemented with a machine-readable manifest; unit test verifies character/variant mapping. |
| Individual scan crop import | Implemented for PNG/JPEG/WebP; unit test covers clean synthetic crop only. |
| Perspective/template scan processing | Implemented locally with marker detection, homography, cell extraction, and review; synthetic fixtures only, no real-photo validation. |
| TTF/OTF compilation and GSUB | Implemented and locally verified for checked-in synthetic TTF/CFF OTF examples using isolated FontTools 4.58.0; not verified across arbitrary user projects. |
| Independent shaping validation | HarfBuzz verifies checked-in example substitutions, stylistic sets, and kerning; OTS and platform compatibility remain unverified. |
| Browser PWA/offline cache | Browser frontend, IndexedDB project store, install manifest, PDF.js scan review, Pyodide/FontTools TTF/CFF OTF export, HarfBuzz shaping checks, and service-worker cache implemented in `web/`; Playwright/Chromium verifies offline PDF review and export. Other browsers remain unverified. |

## Decision

Retain the existing PDF app without claiming it is a font generator. Add a separate local desktop workflow to avoid a disruptive framework migration. This is a staged engineering path, not completion of the requested production scope.
