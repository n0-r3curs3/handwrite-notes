# Implementation plan

## Current stage

Inkform supplies local stroke capture, project JSON/ZIP persistence, variant limits, printable A4/Letter templates, PDF rendering, marker-based perspective mapping, manifest-driven segmentation/review, and FontTools-based TTF/CFF OTF compilation.

Recent user-facing additions include schema-v7 autosave recovery, optional pressure-aware stroke capture, manual kerning pairs, right-bearing and non-destructive transform controls, cancellable background font export, bounded stroke undo/redo, selectable character packs and Unicode-name/code-point entry, a filterable glyph library, rectangular scan-crop editing, connected-component review, and last-saved-size quota warnings.

## Status against `v3_goals.txt`

| Goal area | Status |
| --- | --- |
| §6 Digital capture | Partial: normalized x/y and optional event-provided pressure persist and affect drawn outlines; ordinary Tk events have no pressure field, and touch, tablet integration, guides, and bulk entry remain unverified or absent. |
| §7 Scanned input | Partial: templates, perspective mapping, crop adjustment, thresholding, component include/exclude, and cancellable background rendering/extraction exist; real scans, page-level editing, and advanced tracing lack validation or implementation. |
| §8 Unicode packs | Partial: Basic Latin, Filipino, Extended Latin, and Symbols packs plus code-point/name entry exist; full shaping and multi-code-point sequences do not. |
| §9 Variants | Implemented and locally verified for synthetic TTF/OTF: default `calt` produces adjacent differing variants, while `rand` remains explicit and optional. True random selection, broad project coverage, and platform behavior remain unverified. |
| §10 Glyph editing | Partial: strokes, advance/left/right bearings, non-destructive scale/position/rotation, manual kerning pairs, scan crop, and component selection exist; counters and contour-point editing do not. |
| §14 User interface | Partial: desktop project shelf, glyph library, variant slots, scan review, and a responsive browser editor with semantic controls and keyboard drawing exist; accessibility and platform acceptance remain untested. |
| §11–13 Fonts and preview | Synthetic TTF/CFF OTF exports pass FontTools structure/checksum and HarfBuzz GSUB/GPOS checks. Full project coverage, compiled-font GUI preview, OTS, and platform compatibility remain unverified. |
| §15–16 Storage and performance | Partial: desktop autosave/recovery, JSON/ZIP, migrations, bounded cancellable scan/font workers, and browser IndexedDB, JSON exchange, local PDF.js/FontTools/HarfBuzz assets, and service-worker offline cache exist. Playwright/Chromium verifies PDF review and font export after network disconnection; broader browser compatibility remains unverified. |
| §19–20 QA and completion | Partial: local regression suite passes; real scans, accessibility, compatibility, and release-font evidence remain absent. |

## Remaining release blockers

1. Validate exported binaries from representative user projects and add OTS validation when available.
2. Retain HarfBuzz shaping checks for required strings and mixed variant counts; verify compatibility across applications and platforms.
3. Improve overwrite-or-skip selection and page-level extraction correction; rectangular crop editing and connected-component include/exclude review now exist.
4. Improve scanned contour tracing, counters/holes, component handling, bounding-box normalization, and metrics. Validate against real scans with varied lighting and perspective.
5. Add baseline transforms, compare/export workflow polish, and verify transformed geometry and right bearings in exported binaries.
6. Add shelf search/filter and broader project-management UX. Glyph-library status filters, local open/save/duplicate/delete, ZIP backup-before-delete, atomic autosave/recovery, schema migrations, and per-project size warnings now exist.
7. Add real tablet pressure integration, broaden offline validation, and test accessibility/browser compatibility. The browser edition supports local projects, drawing, raster/PDF crop review, printable HTML templates, schema-v7 JSON exchange, IndexedDB, offline cache, and browser TTF/CFF OTF export.
8. Extend independently validated example TTF/OTF evidence to OTS, broad project coverage, and platform compatibility.

No release-complete claim is permitted until mandatory checks pass with recorded artifacts.
