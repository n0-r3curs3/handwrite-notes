# Inkform Studio browser edition

This browser app works with the desktop Inkform project format. It provides local projects, normalized stroke capture, raster and PDF scan review, printable templates, JSON exchange, browser TTF/OTF compilation, and an installable offline shell.

## Run locally

From the repository root:

```bash
python -m http.server 8000 --directory web
```

Open `http://localhost:8000`. Service workers require HTTPS or a secure local origin such as `localhost`; opening `index.html` with `file://` does not enable offline installation.

The first page load installs a local service-worker cache containing the app and pinned PDF.js, Pyodide/FontTools, and HarfBuzz assets. Cache installation needs roughly 32 MiB. Later navigation and processing can run offline. Projects use IndexedDB and remain in the current browser profile. Export JSON backups to move projects or protect against browser data loss.

## Available workflow

- Create, rename, duplicate, delete, and reopen projects.
- Draw with Pointer Events from mouse, stylus, or touch. Pen pressure is saved when the browser reports it.
- Draw with keyboard: focus the canvas, press Space to start a stroke, use arrow keys, then press Space to finish.
- Save up to five glyph variants, switch samples, select a default, or remove a sample.
- Import one PNG, JPEG, or WebP crop. The browser stores source bytes as Base64 and traces a bounded 256-pixel preview.
- Open scanned PDF files up to 25 MiB and 30 pages. A local worker renders pages; drag-select handwritten cells, adjust threshold, review extraction warnings, assign Unicode characters, and import samples in any page order.
- Generate a printable A4 HTML sheet with SVG marks and a project-compatible template manifest. Open the downloaded sheet and print at 100%.
- Import and export versioned JSON compatible with desktop schema v7. Legacy schema versions 1–6 migrate before use.
- Compile and download real TTF (`glyf`) and OTF (`CFF`) fonts in a local Web Worker. FontTools verifies outline tables and HarfBuzz verifies contextual alternates before download.

Raster image import accepts files up to 25 MiB and 20 megapixels. PDF pages render at no more than 1800 pixels per side. FontTools 4.51.0 runs in pinned Pyodide 0.27.7; desktop FontTools remains pinned separately in `requirements-fonts.txt`.

PDF review currently uses manual page-crop selection and character assignment. It does not detect registration marks, map template cells automatically, or correct perspective. Raster tracing uses row-run contours, not smooth curve fitting. Advanced scan correction remains a desktop workflow.

## Dependencies and tests

Dependencies are exact-pinned in `package.json` and `package-lock.json`. `vendor/` contains runtime assets; no CDN or external runtime request is used. Rebuild those assets with `npm ci && npm run vendor`. That build-time command fetches the pinned FontTools wheel and checks its SHA-256.

```bash
npm ci
npm run test:install
npm test
```

`npm test` runs Node contracts and Playwright/Chromium workflows for PDF rendering/crop import, TTF and CFF OTF export, real HarfBuzz shaping, and offline cache use. The Chromium suite blocks external HTTPS requests.
