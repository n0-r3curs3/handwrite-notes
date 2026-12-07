import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import {
  addVariant,
  createProject,
  createTemplate,
  migrateProject,
  validateProject,
} from "../project.mjs";
import { resolveStaticAsset, STATIC_ASSETS } from "../asset-routes.mjs";
import { traceLuminance } from "../image-processing.mjs";
import { createDesktopFontHandoff } from "../font-handoff.mjs";
import {
  deleteProject,
  getProject,
  listProjects,
  openProjectDatabase,
  putProject,
} from "../storage.mjs";

const webDirectory = dirname(dirname(fileURLToPath(import.meta.url)));
const repositoryDirectory = dirname(webDirectory);
const readWeb = (path) => readFile(join(webDirectory, path), "utf8");

test("static app routes resolve to existing local assets", async () => {
  const mapping = new Map([
    ["/", "index.html"],
    ["/index.html", "index.html"],
    ["/styles.css", "styles.css"],
    ["/app.mjs", "app.mjs"],
    ["/project.mjs", "project.mjs"],
    ["/storage.mjs", "storage.mjs"],
    ["/image-processing.mjs", "image-processing.mjs"],
    ["/font-handoff.mjs", "font-handoff.mjs"],
    ["/font-export.mjs", "font-export.mjs"],
    ["/font-export-worker.mjs", "font-export-worker.mjs"],
    ["/browser-font-export.py", "browser-font-export.py"],
    ["/font-shaping.mjs", "font-shaping.mjs"],
    ["/pdf-scan.mjs", "pdf-scan.mjs"],
    ["/asset-routes.mjs", "asset-routes.mjs"],
    ["/vendor/asset-manifest.json", "vendor/asset-manifest.json"],
    ["/manifest.webmanifest", "manifest.webmanifest"],
    ["/icon.svg", "icon.svg"],
    ["/sw.js", "sw.js"],
    ["/sw-assets.js", "sw-assets.js"],
  ]);
  for (const [route, asset] of mapping) {
    assert.equal(resolveStaticAsset(route), asset);
    await readFile(join(webDirectory, asset));
  }
  assert.equal(resolveStaticAsset("/missing.js"), null);
  assert.equal(resolveStaticAsset("/../README.md"), null);
  assert.equal(resolveStaticAsset("/index.html?offline=1"), null);
});

test("HTML and service worker use a complete local-only offline asset set", async () => {
  const html = await readWeb("index.html");
  const app = await readWeb("app.mjs");
  const serviceWorker = await readWeb("sw.js");
  const workerAssets = await readWeb("sw-assets.js");
  const pdfModule = await readWeb("pdf-scan.mjs");
  const fontWorker = await readWeb("font-export-worker.mjs");
  const fontExporter = await readWeb("browser-font-export.py");
  const shaping = await readWeb("font-shaping.mjs");
  const stylesheet = await readWeb("styles.css");
  const manifest = JSON.parse(await readWeb("manifest.webmanifest"));
  assert.match(html, /rel="manifest" href="\.\/manifest\.webmanifest"/);
  assert.match(html, /type="module" src="\.\/app\.mjs"/);
  assert.match(serviceWorker, /caches\.open\(CACHE_NAME\)/);
  assert.match(serviceWorker, /caches\.match\("\.\/index\.html"\)/);
  assert.match(serviceWorker, /request\.mode === "navigate"/);
  assert.deepEqual(manifest.icons[0].src, "./icon.svg");
  assert.match(workerAssets, /"\.\/image-processing\.mjs"/);
  assert.match(workerAssets, /"\.\/pdf-scan\.mjs"/);
  assert.match(workerAssets, /"\.\/font-export-worker\.mjs"/);
  assert.match(workerAssets, /"\.\/vendor\/asset-manifest\.json"/);
  assert.match(workerAssets, /"\.\/sw-assets\.js"/);
  assert.match(workerAssets, /"\.\/sw\.js"/);
  const cachedAssets = [...workerAssets.matchAll(/"\.\/([^"]*)"/g)]
    .map((match) => match[1] || "");
  const declaredAssets = STATIC_ASSETS.map((asset) => asset.slice(2));
  assert.deepEqual(cachedAssets, declaredAssets);
  assert.match(html, /aria-live="polite"/);
  assert.match(html, /drawing-instructions/);
  assert.match(html, /export-ttf/);
  assert.match(html, /export-otf/);
  assert.match(html, /Review scanned PDF/);
  assert.match(html, /id="save-local"/);
  const ids = new Set([...html.matchAll(/\bid="([^"]+)"/g)].map((match) => match[1]));
  for (const [, labelledId] of html.matchAll(/<label\b[^>]*\bfor="([^"]+)"/g)) {
    assert.ok(ids.has(labelledId), `label target not found: ${labelledId}`);
  }
  assert.match(app, /ArrowLeft/);
  assert.match(app, /beforeinstallprompt/);
  assert.match(stylesheet, /:focus-visible/);
  assert.match(stylesheet, /prefers-reduced-motion/);
  assert.match(stylesheet, /max-width: 620px/);
  assert.match(stylesheet, /min-height: 44px/);
  for (const asset of STATIC_ASSETS) {
    const route = asset === "./" ? "/" : `/${asset.slice(2)}`;
    assert.ok(resolveStaticAsset(route), `missing static route for ${asset}`);
  }
  for (const asset of ["index.html", "app.mjs", "styles.css", "sw.js", "sw-assets.js",
    "font-export-worker.mjs"]) {
  assert.doesNotMatch(await readWeb(asset), /https?:\/\//, `${asset} must not request remote resources`);
  }
  assertContrast(stylesheet, "--ink", "--surface", 4.5);
  assertContrast(stylesheet, "--muted", "--surface", 4.5);
  assertContrast(stylesheet, "--on-primary", "--violet", 4.5);
  assertContrast(stylesheet, "--on-accent", "--teal", 4.5);
  assert.match(pdfModule, /pdfjs\.getDocument/);
  assert.match(pdfModule, /isEvalSupported: false/);
  assert.match(fontWorker, /loadPyodide/);
  assert.match(fontWorker, /loadPackage\("fonttools"\)/);
  assert.match(fontExporter, /feature calt/);
  assert.match(fontExporter, /feature ss/);
  assert.match(shaping, /validateContextualAlternates/);
});

test("browser project format validates against the shared schema-v7 fixture", async () => {
  const fixture = JSON.parse(await readFile(
    join(repositoryDirectory, "examples", "shared_schema_v7_project.json"), "utf8",
  ));
  assert.equal(validateProject(fixture), fixture);
  assert.equal(fixture.characters.A.variants[0].transform.scale_x, 1.1);
  assert.match(fixture.characters.A.variants[1].source_image, /^iVBOR/);
  const legacy = JSON.parse(await readFile(
    join(repositoryDirectory, "examples", "sample_project.json"), "utf8",
  ));
  const original = structuredClone(legacy);
  const migrated = migrateProject(legacy);
  assert.equal(migrated.schema_version, 7);
  assert.equal(migrated.characters.a.variants[0].right_bearing, 50);
  assert.equal(legacy.schema_version, original.schema_version);
  assert.throws(() => validateProject({ ...fixture, schema_version: 6 }), /schema/);
});

test("browser projects support capture, five variants, and safe rejection of a sixth", () => {
  const project = createProject("Browser fixture");
  for (let index = 0; index < 5; index += 1) {
    addVariant(project, "ñ", [[[0.1, 0.2], [0.8, 0.9]]]);
  }
  assert.equal(project.characters["ñ"].variants.length, 5);
  assert.equal(project.characters["ñ"].default_variant_id, project.characters["ñ"].variants[0].id);
  assert.throws(() => addVariant(project, "ñ", []), /Maximum of 5/);
  assert.throws(() => addVariant(project, "x", [[[NaN, 0.5]]]), /stroke coordinates/);
});

test("schema-v7 desktop handoff helper remains backward-compatible", () => {
  const project = createProject("Browser Export");
  addVariant(project, "ñ", [[[0.1, 0.2], [0.8, 0.9]]]);
  for (const format of ["ttf", "otf"]) {
    const handoff = createDesktopFontHandoff(project, format);
    assert.equal(handoff.filename, "Browser-Export-font-source.json");
    assert.equal(handoff.format, format);
    assert.match(handoff.instructions, new RegExp(`Export ${format.toUpperCase()}`));
    const roundTrip = JSON.parse(handoff.content);
    assert.equal(validateProject(roundTrip), roundTrip);
    assert.equal(roundTrip.characters["ñ"].variants.length, 1);
  }
  assert.throws(() => createDesktopFontHandoff(project, "woff"), /TTF or OTF/);
  assert.throws(() => createDesktopFontHandoff({ schema_version: 99 }, "ttf"), /schema/);
  assert.throws(() => createDesktopFontHandoff({ ...project, characters: {
    a: { variants: Array.from({ length: 6 }, (_, index) => ({ id: `v${index}` })) },
  } }, "ttf"), /variant/i);
});

test("printable template manifest matches desktop field names and covers every sample", () => {
  const { manifest, printableHtml } = createTemplate("A&ñ", 3, "fixture-project");
  assert.equal(manifest.template_version, 1);
  assert.equal(manifest.project_id, "fixture-project");
  assert.deepEqual(manifest.page_size, [2480, 3508]);
  assert.deepEqual(manifest.page_ids.length, 1);
  assert.equal(manifest.cells.length, 9);
  assert.equal(manifest.cells[0].character, "A");
  assert.equal(manifest.cells[0].variant, 1);
  assert.match(printableHtml, /@page\{size:A4/);
  assert.match(printableHtml, /&amp; · sample/);
  const multipage = createTemplate("abcdefghijklmnopqrstuvwxy", 5);
  assert.ok(multipage.manifest.page_ids.length > 1);
  assert.equal(multipage.manifest.cells.length, 125);
  assert.equal(
    [...multipage.printableHtml.matchAll(/class="sheet"/g)].length,
    multipage.manifest.page_ids.length,
  );
});

test("raster trace generates normalized desktop-compatible row-run strokes", () => {
  const rgba = new Uint8ClampedArray([
    255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255,
    255, 255, 255, 255, 0, 0, 0, 255, 255, 255, 255, 255,
    255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255,
  ]);
  const result = traceLuminance(3, 3, rgba);
  assert.deepEqual(result.strokes, [[[1 / 3, 1 / 3], [2 / 3, 1 / 3], [2 / 3, 2 / 3], [1 / 3, 2 / 3]]]);
  assert.equal(result.warnings.length, 0);
  assert.throws(() => traceLuminance(3, 3, rgba, 300), /Threshold/);
  assert.deepEqual(traceLuminance(2, 2, new Uint8ClampedArray(16)).strokes, []);
});

test("IndexedDB adapter creates, saves, lists, loads, and deletes projects", async () => {
  const rows = new Map();
  const storeNames = new Set();
  const indexedDBApi = {
    open() {
      const request = {};
      const database = {
        objectStoreNames: { contains: (name) => storeNames.has(name) },
        createObjectStore(name) { storeNames.add(name); },
        transaction() {
          const transaction = {
            objectStore() {
              return {
                put(value) {
                  rows.set(value.project_id, structuredClone(value));
                  queueMicrotask(() => transaction.oncomplete?.());
                },
                get(key) { return makeRequest(rows.get(key)); },
                getAll() { return makeRequest([...rows.values()]); },
                delete(key) {
                  rows.delete(key);
                  queueMicrotask(() => transaction.oncomplete?.());
                },
              };
            },
          };
          return transaction;
        },
      };
      queueMicrotask(() => {
        request.result = database;
        request.onupgradeneeded?.();
        request.onsuccess?.();
      });
      return request;
    },
  };
  const database = await openProjectDatabase(indexedDBApi);
  const project = createProject("IndexedDB contract");
  await putProject(project, database);
  assert.equal((await getProject(project.project_id, database)).metadata.family, "IndexedDB contract");
  assert.deepEqual((await listProjects(database)).map((item) => item.project_id), [project.project_id]);
  await deleteProject(project.project_id, database);
  assert.deepEqual(await listProjects(database), []);
});

function makeRequest(result) {
  const request = { result };
  queueMicrotask(() => request.onsuccess?.());
  return request;
}

function assertContrast(stylesheet, foregroundName, backgroundName, minimum) {
  const variables = new Map(
    [...stylesheet.matchAll(/--([\w-]+):\s*(#[0-9a-f]{6})/gi)]
      .map(([, name, value]) => [`--${name}`, value]),
  );
  const foreground = variables.get(foregroundName);
  const background = variables.get(backgroundName);
  assert.ok(foreground && background, `missing color token ${foregroundName}/${backgroundName}`);
  const luminance = (hex) => {
    const channels = hex.slice(1).match(/.{2}/g).map((value) => parseInt(value, 16) / 255)
      .map((value) => value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
    return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722;
  };
  const values = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
  assert.ok((values[0] + 0.05) / (values[1] + 0.05) >= minimum, `contrast too low: ${foregroundName}`);
}
