# Third-party notices

No code from fontsketch, hw2font, Jitter, FontTools, HarfBuzz, OpenType Sanitizer, or perfect-freehand has been copied into this repository as part of the Inkform work.

| Component | Use | License / status |
| --- | --- | --- |
| Python standard library | Project serialization, ZIP backups, UI support | Python license; included with Python distribution. |
| Pillow | Existing PDF rendering and new local image/template handling | MIT-CMU; dependency already declared in `requirements.txt`. |
| pypdf | Local PDF page metadata and page-count validation | BSD-3-Clause; dependency already declared in `requirements.txt`. |
| Poppler `pdftoppm` | Local rasterization of imported scan PDF pages | GPL-2.0-or-later; provided by the host OS, not bundled by this repository. |
| FontTools | Local font compilation and inspection | MIT; pinned in `requirements-fonts.txt`; isolated FontTools 4.58.0 used to build and inspect synthetic examples. |
| DejaVu Sans | Template labels when present at the Linux system path | License depends on system installation; template labels are not embedded as font assets. |
| PDF.js | Browser-local PDF rendering, including bundled CMaps and standard fonts | Apache-2.0; pinned `pdfjs-dist` 4.10.38; license and font notices included under `web/vendor/`. |
| Pyodide | Browser-local CPython/WASM runtime | MPL-2.0; pinned `pyodide` 0.27.7; unmodified runtime assets included under `web/vendor/`. |
| FontTools for Pyodide | Browser TTF/CFF OTF compilation and structural validation | MIT; 4.51.0 wheel SHA-256 `0c9a46b9246333de02d0fe02c0580840d7136744121f256a870218ed7482b607`; downloaded by the asset-vendor script and included under `web/vendor/pyodide/`. |
| HarfBuzz.js | Browser-local OpenType shaping verification | MIT; pinned `harfbuzzjs` 1.6.4; bundled WASM and license under `web/vendor/`. |
| Playwright | Chromium browser end-to-end tests only | Apache-2.0; pinned `@playwright/test` 1.65.2; development dependency. |

The web dependencies are exact-pinned in `web/package-lock.json`. No CDN is used at runtime. Review licenses and preserve notices for redistributed assets and generated release artifacts before packaging. No upstream SHA is recorded because no upstream repository was fetched.
