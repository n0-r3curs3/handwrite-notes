# Font compatibility

Inkform writes TrueType outlines for `.ttf` and CFF outlines for `.otf` through pinned FontTools 4.58.0. Checked-in synthetic exports have been parsed independently, and table checksums validate. Reports: `examples/sample_font.ttf.validation.json` and `examples/sample_font.otf.validation.json`.

The project emits `salt` substitutions and repeated-character `calt` rules. HarfBuzz shared-library tests verify alternate glyph IDs with `calt` enabled/disabled and `salt` enabled. Tests also verify `kern` positioning on/off and equivalent behavior in both outline formats. This does not establish support in target applications. Users may need to enable contextual alternates or stylistic alternates in their typography application.

The browser PWA compiles TTF and CFF OTF fonts with bundled FontTools 4.51.0 in Pyodide 0.27.7. FontTools checks format tables and checksums. HarfBuzz WASM shapes representative repeated and Unicode text with contextual alternates enabled and disabled. Playwright/Chromium validates browser-generated outputs; compatibility in desktop applications remains untested.

The browser bundles pinned PDF.js for local page rendering and worker-based crop review. Review is manual: registration detection, perspective correction, and automatic template-cell mapping are not implemented.

No operating-system, word processor, design application, Chromium, Firefox, or Safari compatibility matrix has been tested. Google Docs generally does not use arbitrary locally installed fonts, but no product-specific test was run here.

The local test run targets Linux `6.18.57-1-lts`, Python `3.14.8`, Tk `8.6`, and Pillow `12.3.0`. Autosave-path logic has unit coverage for Windows, macOS, and XDG/Linux branches, but those operating systems were not executed. `pdftoppm` and a HarfBuzz shared library are available locally; `hb-shape` and `ots-sanitize` are unavailable.

Remaining release gate: sanitize with OTS when available and test browser, operating-system, and desktop-application compatibility. Current HarfBuzz tests use the specimens listed in `TESTING.md`.
