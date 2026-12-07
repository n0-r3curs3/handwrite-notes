# Architecture

Inkform has two local-first frontends: a Python/Tk desktop app and a browser PWA in `web/`. Neither requires an account, backend, or third-party service. The browser edition bundles pinned PDF.js, Pyodide/FontTools, and HarfBuzz WASM assets; it needs a local static host for service-worker installation.

## Data flow

`inkform_gui.py` captures normalized pointer paths with optional normalized pressure and calls `inkform.py`. The domain module validates schema version 7 and the five-variant maximum, stores manual kerning pairs and non-destructive glyph transforms, saves portable JSON or ZIP backups, manages a local project shelf, creates printable PDF templates with deterministic manifests and fiducials, renders PDF scans locally, corrects perspective, segments manifest cells for review, and compiles vector outlines with FontTools. `validate_font.py` inspects saved binaries with FontTools.

Each character maps to one default variant and up to four alternates. Only the default is mapped in cmap. Exported alternate outlines receive production glyph names and `salt`/`calt` GSUB features. TrueType uses `glyf`; CFF OpenType uses `CFF `.

## Persistence and privacy

Project files contain x/y strokes with optional pressure values, kerning pairs, per-character editor drafts, variant metrics/transforms, template manifests, and Base64-encoded imported source images. Schema migrations convert versions 1–6 to version 7 without mutating source data. A debounced atomic autosave lives in the platform's local application-data directory; startup recovery is user-confirmed. Font compilation runs in a cancellable background thread and writes to a temporary file before replacing output. The project shelf stores separate JSON projects and writes a full ZIP backup before confirmed deletion. User-managed JSON and ZIP backups remain available. No telemetry or network calls are present in Inkform.

The browser app uses the same schema-v7 JSON fields, ports schema migrations and validation, stores projects in IndexedDB, and imports/exports portable JSON. A shared fixture is validated by both Python and Node tests. The service worker caches the app and pinned local runtimes. Browser workers render PDF pages and compile TTF/CFF OTF fonts; manual PDF crop review assigns Unicode characters, FontTools checks binaries, and HarfBuzz WASM verifies contextual substitutions.

## Boundaries

The desktop design supports offline use after dependencies are installed. Scan import, PDF rasterization, template extraction, threshold rescans, and crop tracing run in cancellable background threads; Tk operations remain on the UI thread. Playwright/Chromium tests cover browser PDF rendering, crop import, font export/shaping, and offline cache use. Browser PDF review does not correct perspective or automatically map template cells. Other browsers, real photographed scans, install prompts, and target font applications remain unverified. See `KNOWN_LIMITATIONS.md`.

Desktop PDF import uses local `pdftoppm`; Pillow and pypdf handle local image/PDF data. Desktop FontTools remains an explicit local dependency. Browser export uses bundled FontTools and HarfBuzz WASM.
