import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";

const projectRoot = resolve(import.meta.dirname, "../..");
const handwrittenPdf = resolve(projectRoot, "sample_input_handwritten.pdf");
const fontFixture = JSON.parse(await readFile(
  resolve(projectRoot, "examples/font_export_project.json"),
  "utf8",
));

test("PDF scan review renders pages offline and imports a reviewed crop", async ({ page, context }) => {
  page.setDefaultTimeout(15_000);
  page.on("console", (message) => console.log(`[browser console] ${message.type()}: ${message.text()}`));
  page.on("pageerror", (error) => console.log(`[browser error] ${error.message}`));
  await context.route("https://**", (route) => route.abort());
  await page.goto("/");
  await page.evaluate(async () => {
    await navigator.serviceWorker.ready;
    const cache = await caches.open("inkform-studio-shell-v2");
    const keys = await cache.keys();
    for (const asset of [
      "/vendor/pdfjs/pdf.mjs",
      "/vendor/pdfjs/pdf.worker.mjs",
      "/vendor/pyodide/pyodide.asm.wasm",
    ]) {
      if (!keys.some((request) => request.url.endsWith(asset))) {
        throw new Error(`Offline runtime cache is missing ${asset}`);
      }
    }
  });
  await context.setOffline(true);
  await page.locator("#scan-pdf").setInputFiles(handwrittenPdf);
  await expect(page.locator("#pdf-review")).toBeVisible();
  await expect(page.locator("#pdf-review-status")).toContainText("Page 1 of 1");

  const canvas = page.locator("#pdf-page-canvas");
  const bounds = await canvas.boundingBox();
  expect(bounds).not.toBeNull();
  await page.mouse.move(bounds.x + bounds.width * 0.04, bounds.y + bounds.height * 0.04);
  await page.mouse.down();
  await page.mouse.move(bounds.x + bounds.width * 0.66, bounds.y + bounds.height * 0.31);
  await page.mouse.up();
  await page.locator("#pdf-preview-crop").click();
  await expect(page.locator("#pdf-import-crop")).toBeEnabled();
  await page.locator("#pdf-import-crop").click();
  await expect(page.locator("#variant-count")).toHaveText("1/5");
  await expect(page.locator("#scan-status")).toContainText("Imported a from PDF page 1");
  expect(await page.locator("#pdf-crop-canvas").evaluate((canvas) => canvas.width)).toBeGreaterThan(0);
});

test("browser exports real TTF and CFF OTF with verified GSUB shaping and offline shell", async ({ page, context }) => {
  page.setDefaultTimeout(15_000);
  page.on("console", (message) => console.log(`[browser console] ${message.type()}: ${message.text()}`));
  page.on("pageerror", (error) => console.log(`[browser error] ${error.message}`));
  await context.route("https://**", (route) => route.abort());
  await page.goto("/");
  const canvas = page.locator("#drawing-canvas");
  const bounds = await canvas.boundingBox();
  expect(bounds).not.toBeNull();
  for (const [index, shape] of ["line", "arc"].entries()) {
    await canvas.scrollIntoViewIfNeeded();
    const currentBounds = await canvas.boundingBox();
    await page.mouse.move(currentBounds.x + currentBounds.width * 0.25, currentBounds.y + currentBounds.height * 0.25 + index * 12);
    await page.mouse.down();
    if (shape === "line") {
      await page.mouse.move(currentBounds.x + currentBounds.width * 0.7, currentBounds.y + currentBounds.height * 0.7);
    } else {
      await page.mouse.move(currentBounds.x + currentBounds.width * 0.55, currentBounds.y + currentBounds.height * 0.35);
      await page.mouse.move(currentBounds.x + currentBounds.width * 0.7, currentBounds.y + currentBounds.height * 0.65);
    }
    await page.mouse.up();
    await expect(page.locator("#save-variant")).toBeEnabled();
    await page.locator("#save-variant").click();
    await expect(page.locator("#variant-count")).toHaveText(`${index + 1}/5`);
  }
  await expect(page.locator("#variant-count")).toHaveText("2/5");

  for (const format of ["ttf", "otf"]) {
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.locator(`#export-${format}`).click(),
    ]);
    const outputPath = test.info().outputPath(`browser-example.${format}`);
    await download.saveAs(outputPath);
    const signature = [...(await readFile(outputPath)).subarray(0, 4)];
    if (format === "ttf") expect(signature).toEqual([0, 1, 0, 0]);
    else expect(signature).toEqual([79, 84, 84, 79]);
    await expect(page.locator("#editor-status")).toContainText("HarfBuzz calt passed");
  }

  const shaping = await page.evaluate(async (project) => {
    const { compileFont } = await import("/font-export.mjs");
    const { shapeFont } = await import("/font-shaping.mjs");
    const samples = [
      "aaaaaaa",
      "banana banana banana",
      "bookkeeper",
      "Mississippi",
      "ÑñÑñÑñ",
      "Pilipinas, España, ₱1,234.50!",
    ];
    const results = {};
    for (const format of ["ttf", "otf"]) {
      const { bytes, report } = await compileFont(project, format);
      results[format] = {
        report,
        samples: samples.map((text) => ({
          text,
          enabled: shapeFont(bytes, text, true),
          disabled: shapeFont(bytes, text, false),
        })),
      };
    }
    return results;
  }, fontFixture);
  for (const [format, outline] of [["ttf", "glyf"], ["otf", "CFF"]]) {
    const result = shaping[format];
    expect(result.report.outline_table).toBe(outline);
    expect(result.report.table_checksums_valid).toBe(true);
    expect(result.report.gsub_features).toContain("calt");
    expect(result.report.gsub_features).toContain("salt");
    for (const sample of result.samples) {
      expect(sample.enabled).toHaveLength(Array.from(sample.text).length);
      expect(sample.disabled).toHaveLength(Array.from(sample.text).length);
      expect(sample.enabled.every((glyphId) => glyphId !== 0)).toBe(true);
      for (const codepoint of Array.from(sample.text, (character) => character.codePointAt(0))) {
        expect(result.report.unicode_codepoints).toContain(codepoint);
      }
    }
    expect(new Set(shaping[format].samples[0].enabled).size).toBeGreaterThan(1);
    expect(new Set(shaping[format].samples[0].disabled).size).toBe(1);
  }

  await page.evaluate(async () => {
    await navigator.serviceWorker.ready;
    const cache = await caches.open("inkform-studio-shell-v2");
    const keys = await cache.keys();
    if (!keys.some((request) => request.url.endsWith("/vendor/pyodide/pyodide.asm.wasm"))
      || !keys.some((request) => request.url.endsWith("/vendor/pdfjs/pdf.worker.mjs"))) {
      throw new Error("Offline runtime cache is incomplete");
    }
  });
  await context.setOffline(true);
  await page.reload();
  await expect(page.locator("#connection-status")).toContainText("Offline");
  await expect(page.locator("#export-ttf")).toBeVisible();
});
