import {
  addVariant,
  createProject,
  createTemplate,
  migrateProject,
  validateProject,
} from "./project.mjs";
import {
  deleteProject,
  listProjects,
  openProjectDatabase,
  putProject,
} from "./storage.mjs";
import { prepareScannedImage, traceLuminance } from "./image-processing.mjs";
import { compileFont } from "./font-export.mjs";
import { validateContextualAlternates } from "./font-shaping.mjs";
import { closePdf, openPdf, renderPdfPage } from "./pdf-scan.mjs";

const byId = (id) => document.getElementById(id);
const canvas = byId("drawing-canvas");
const context = canvas.getContext("2d");
const familyInput = byId("family-name");
const characterInput = byId("character-input");
const projectList = byId("project-list");
const variantList = byId("variant-list");
const editorStatus = byId("editor-status");
const saveStatus = byId("save-status");
const connectionStatus = byId("connection-status");

let project = createProject();
let character = "a";
let draftStrokes = [];
let currentStroke = null;
let keyboardDrawing = false;
let keyboardPosition = [0.5, 0.5];
let selectedVariantId = null;
let database;
let saveTimer;
let installPrompt;
let scanPdf = null;
let scanPageCount = 0;
let scanPageNumber = 1;
let scanProjectId = null;
let scanCrop = null;
let scanDrag = null;
let scanTraced = null;
const MAX_PROJECT_BYTES = 64 * 1024 * 1024;
const PROJECT_WARNING_BYTES = 48 * 1024 * 1024;

function report(message, target = editorStatus) {
  target.textContent = message;
}

function safeFilename(value) {
  return (value || "inkform-project").normalize("NFKD").replace(/[^\p{Letter}\p{Number}-]+/gu, "-")
    .replace(/^-+|-+$/g, "").slice(0, 64) || "inkform-project";
}

function download(filename, content, type) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.hidden = true;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function updatePdfCropOverlay() {
  const canvasRect = byId("pdf-page-canvas").getBoundingClientRect();
  const frameRect = byId("pdf-page-canvas").parentElement.getBoundingClientRect();
  const [x1, y1, x2, y2] = scanCrop ?? [0, 0, 0, 0];
  const sx = canvasRect.width / byId("pdf-page-canvas").width;
  const sy = canvasRect.height / byId("pdf-page-canvas").height;
  const selection = byId("pdf-crop-selection");
  selection.hidden = !scanCrop;
  selection.style.left = `${canvasRect.left - frameRect.left + x1 * sx}px`;
  selection.style.top = `${canvasRect.top - frameRect.top + y1 * sy}px`;
  selection.style.width = `${(x2 - x1) * sx}px`;
  selection.style.height = `${(y2 - y1) * sy}px`;
}

async function renderReviewPage(pageNumber) {
  if (!scanPdf || pageNumber < 1 || pageNumber > scanPageCount) return;
  byId("pdf-review-status").textContent = `Rendering page ${pageNumber} locally…`;
  byId("pdf-import-crop").disabled = true;
  scanCrop = null;
  scanTraced = null;
  byId("pdf-crop-selection").hidden = true;
  byId("pdf-crop-warning").textContent = "Select a crop, then review extraction before importing.";
  const pageCanvas = byId("pdf-page-canvas");
  await renderPdfPage(pageNumber, pageCanvas);
  scanPageNumber = pageNumber;
  byId("pdf-page-number").value = pageNumber;
  byId("pdf-page-count").textContent = `of ${scanPageCount}`;
  byId("pdf-review-status").textContent = `Page ${pageNumber} of ${scanPageCount}. Drag over one handwritten cell.`;
}

function reviewPdfCrop() {
  if (!scanCrop) throw new Error("Drag over a handwriting cell first.");
  const [x1, y1, x2, y2] = scanCrop;
  if (x2 - x1 < 8 || y2 - y1 < 8) throw new Error("Selected crop is too small.");
  const pageCanvas = byId("pdf-page-canvas");
  const cropCanvas = document.createElement("canvas");
  cropCanvas.width = x2 - x1;
  cropCanvas.height = y2 - y1;
  const cropContext = cropCanvas.getContext("2d", { willReadFrequently: true });
  cropContext.drawImage(pageCanvas, x1, y1, cropCanvas.width, cropCanvas.height,
    0, 0, cropCanvas.width, cropCanvas.height);
  const pixels = cropContext.getImageData(0, 0, cropCanvas.width, cropCanvas.height);
  scanTraced = traceLuminance(
    cropCanvas.width,
    cropCanvas.height,
    pixels.data,
    Number(byId("pdf-threshold").value),
  );
  scanTraced.sourceImage = cropCanvas.toDataURL("image/png").split(",")[1];
  const preview = byId("pdf-crop-canvas");
  const scale = Math.min(240 / cropCanvas.width, 180 / cropCanvas.height, 1);
  preview.width = Math.max(1, Math.round(cropCanvas.width * scale));
  preview.height = Math.max(1, Math.round(cropCanvas.height * scale));
  preview.getContext("2d").drawImage(cropCanvas, 0, 0, preview.width, preview.height);
  byId("pdf-crop-warning").textContent = scanTraced.warnings.length
    ? `${scanTraced.warnings.join(" ")} Quality heuristic: ${scanTraced.quality}.`
    : `Extraction preview ready · quality heuristic ${scanTraced.quality}.`;
  byId("pdf-import-crop").disabled = !scanTraced.strokes.length;
}

function activeRecord() {
  return project.characters[character] ?? { variants: [], default_variant_id: null };
}

function displayedStrokes() {
  const selected = activeRecord().variants.find((variant) => variant.id === selectedVariantId);
  return selected ? selected.strokes : draftStrokes;
}

function paint() {
  const rect = canvas.getBoundingClientRect();
  const width = Math.max(1, rect.width);
  const height = Math.max(1, rect.height);
  const scale = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(width * scale) || canvas.height !== Math.round(height * scale)) {
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
  }
  context.setTransform(scale, 0, 0, scale, 0, 0);
  context.clearRect(0, 0, width, height);
  context.strokeStyle = "#d7d1c6";
  context.lineWidth = 1;
  for (const fraction of [0.25, 0.5, 0.75]) {
    context.beginPath();
    context.moveTo(0, height * fraction);
    context.lineTo(width, height * fraction);
    context.stroke();
  }
  context.strokeStyle = "#28243b";
  context.lineWidth = Math.max(2, width * 0.014);
  context.lineCap = "round";
  context.lineJoin = "round";
  for (const stroke of [...displayedStrokes(), ...(currentStroke ? [currentStroke] : [])]) {
    if (!stroke.length) continue;
    context.beginPath();
    context.moveTo(stroke[0][0] * width, stroke[0][1] * height);
    for (const point of stroke.slice(1)) context.lineTo(point[0] * width, point[1] * height);
    if (stroke.length === 1) context.lineTo(stroke[0][0] * width + 0.1, stroke[0][1] * height + 0.1);
    context.stroke();
  }
}

function persistDraft() {
  project.active_character = character;
  if (draftStrokes.length) {
    project.editor_drafts[character] = { variant_id: null, strokes: draftStrokes };
  } else {
    delete project.editor_drafts[character];
  }
}

function scheduleSave() {
  window.clearTimeout(saveTimer);
  saveStatus.textContent = "Saving locally…";
  saveTimer = window.setTimeout(() => void saveCurrentProject(), 300);
}

async function saveCurrentProject() {
  if (!database) {
    saveStatus.textContent = "Browser storage unavailable; export a JSON backup.";
    return false;
  }
  try {
    persistDraft();
    validateProject(project);
    const projectBytes = new TextEncoder().encode(JSON.stringify(project)).byteLength;
    if (projectBytes > MAX_PROJECT_BYTES) {
      saveStatus.textContent = "Project exceeds the 64 MiB local limit; export and remove large scans.";
      return false;
    }
    await putProject(structuredClone(project), database);
    saveStatus.textContent = projectBytes >= PROJECT_WARNING_BYTES
      ? "Project nearing the 64 MiB limit; export a backup and reduce scan images."
      : `Saved locally · ${new Date().toLocaleTimeString()}`;
    if (navigator.storage?.estimate) {
      try {
        const { usage, quota } = await navigator.storage.estimate();
        if (quota && usage / quota > 0.85) saveStatus.textContent += " Browser storage is over 85% used.";
      } catch {
        // Storage estimates are advisory; successful IndexedDB commit remains authoritative.
      }
    }
    await renderProjectList();
    return true;
  } catch (error) {
    saveStatus.textContent = `Save failed: ${error.message}`;
    return false;
  }
}

async function renderProjectList() {
  if (!database) return;
  const projects = await listProjects(database);
  projectList.replaceChildren();
  for (const saved of projects) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = saved.metadata.family || "Untitled handwriting";
    button.setAttribute("aria-current", String(saved.project_id === project.project_id));
    button.addEventListener("click", async () => {
      try {
        persistDraft();
        if (!await saveCurrentProject()) {
          report("Current project could not be saved; open another project after exporting a backup.");
          return;
        }
        project = migrateProject(saved);
        showProject();
        await saveCurrentProject();
      } catch (error) {
        report(`Could not open project: ${error.message}`);
      }
    });
    item.append(button);
    projectList.append(item);
  }
}

function showProject() {
  familyInput.value = project.metadata.family;
  character = project.active_character && [...project.active_character].length === 1
    ? project.active_character : "a";
  characterInput.value = character;
  draftStrokes = project.editor_drafts?.[character]?.strokes ?? [];
  selectedVariantId = activeRecord().default_variant_id;
  renderVariants();
  paint();
  scheduleSave();
}

function renderVariants() {
  const variants = activeRecord().variants;
  byId("variant-count").textContent = `${variants.length}/5`;
  byId("save-variant").disabled = variants.length >= 5 || draftStrokes.length === 0;
  variantList.replaceChildren();
  for (const variant of variants) {
    const row = document.createElement("li");
    row.className = `variant-row${variant.id === selectedVariantId ? " selected" : ""}`;
    const select = document.createElement("button");
    select.className = "variant-select";
    select.type = "button";
    select.textContent = `${variant.source === "scanned" ? "Scanned" : "Drawn"} sample · ${variant.id.slice(0, 8)}`;
    select.setAttribute("aria-pressed", String(variant.id === selectedVariantId));
    select.addEventListener("click", () => {
      selectedVariantId = variant.id;
      paint();
      renderVariants();
    });
    const defaultMark = document.createElement("span");
    if (variant.id === activeRecord().default_variant_id) {
      defaultMark.className = "default-mark";
      defaultMark.textContent = "DEFAULT";
    } else {
      const setDefault = document.createElement("button");
      setDefault.className = "icon-button";
      setDefault.type = "button";
      setDefault.textContent = "Set default";
      setDefault.setAttribute("aria-label", `Set sample ${variant.id.slice(0, 8)} as default`);
      setDefault.addEventListener("click", () => {
        activeRecord().default_variant_id = variant.id;
        scheduleSave();
        renderVariants();
      });
      row.append(select, setDefault);
    }
    if (variant.id === activeRecord().default_variant_id) row.append(select, defaultMark);
    const remove = document.createElement("button");
    remove.className = "icon-button";
    remove.type = "button";
    remove.textContent = "Remove";
    remove.setAttribute("aria-label", `Remove sample ${variant.id.slice(0, 8)}`);
    remove.addEventListener("click", () => {
      if (!window.confirm("Remove this glyph sample?")) return;
      const record = activeRecord();
      record.variants = record.variants.filter((item) => item.id !== variant.id);
      if (record.default_variant_id === variant.id) {
        record.default_variant_id = record.variants[0]?.id ?? null;
      }
      selectedVariantId = record.default_variant_id;
      scheduleSave();
      renderVariants();
      paint();
    });
    row.append(remove);
    variantList.append(row);
  }
  if (!variants.length) {
    const empty = document.createElement("li");
    empty.className = "side-note";
    empty.textContent = "No samples yet. Draw and save one.";
    variantList.append(empty);
  }
}

function addPointerPoint(event) {
  const rect = canvas.getBoundingClientRect();
  const point = [
    Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)),
    Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height)),
  ];
  if (event.pointerType === "pen" && Number.isFinite(event.pressure) && event.pressure > 0) {
    point.push(Math.min(1, Math.max(0, event.pressure)));
  }
  return point;
}

canvas.addEventListener("pointerdown", (event) => {
  if (!event.isPrimary || event.button > 0) return;
  event.preventDefault();
  keyboardDrawing = false;
  selectedVariantId = null;
  currentStroke = [addPointerPoint(event)];
  canvas.setPointerCapture(event.pointerId);
  paint();
  renderVariants();
});
canvas.addEventListener("pointermove", (event) => {
  if (!currentStroke) return;
  for (const pointEvent of event.getCoalescedEvents?.() ?? [event]) {
    currentStroke.push(addPointerPoint(pointEvent));
  }
  paint();
});
canvas.addEventListener("pointerup", (event) => {
  if (!currentStroke) return;
  currentStroke.push(addPointerPoint(event));
  draftStrokes.push(currentStroke);
  currentStroke = null;
  persistDraft();
  paint();
  renderVariants();
  report("Stroke captured. Save it as a variant when ready.");
  scheduleSave();
});
canvas.addEventListener("pointercancel", () => {
  currentStroke = null;
  paint();
});
canvas.addEventListener("keydown", (event) => {
  if (event.key === " " || event.key === "Enter") {
    if (event.repeat) return;
    event.preventDefault();
    if (!keyboardDrawing) {
      selectedVariantId = null;
      keyboardDrawing = true;
      currentStroke = [[...keyboardPosition]];
      report("Keyboard stroke started. Use arrow keys, then press Space to finish.");
    } else {
      keyboardDrawing = false;
      if (currentStroke?.length > 1) draftStrokes.push(currentStroke);
      currentStroke = null;
      persistDraft();
      renderVariants();
      scheduleSave();
      report("Keyboard stroke saved to draft.");
    }
    paint();
    return;
  }
  if (event.key === "Escape" && keyboardDrawing) {
    event.preventDefault();
    keyboardDrawing = false;
    currentStroke = null;
    paint();
    report("Keyboard stroke cancelled.");
    return;
  }
  const deltas = {
    ArrowLeft: [-0.02, 0],
    ArrowRight: [0.02, 0],
    ArrowUp: [0, -0.02],
    ArrowDown: [0, 0.02],
  };
  if (!deltas[event.key]) return;
  event.preventDefault();
  keyboardPosition = [
    Math.min(1, Math.max(0, keyboardPosition[0] + deltas[event.key][0])),
    Math.min(1, Math.max(0, keyboardPosition[1] + deltas[event.key][1])),
  ];
  if (keyboardDrawing) currentStroke.push([...keyboardPosition]);
  paint();
});
window.addEventListener("resize", paint);

byId("undo-stroke").addEventListener("click", () => {
  if (!draftStrokes.length) return;
  draftStrokes.pop();
  persistDraft();
  paint();
  renderVariants();
  scheduleSave();
});
byId("clear-canvas").addEventListener("click", () => {
  draftStrokes = [];
  selectedVariantId = null;
  persistDraft();
  paint();
  renderVariants();
  scheduleSave();
});
byId("save-variant").addEventListener("click", () => {
  try {
    if (!draftStrokes.length) throw new TypeError("Draw at least one stroke first.");
    const variant = addVariant(project, character, structuredClone(draftStrokes));
    draftStrokes = [];
    delete project.editor_drafts[character];
    selectedVariantId = variant.id;
    persistDraft();
    paint();
    renderVariants();
    report("Glyph sample saved.");
    scheduleSave();
  } catch (error) {
    report(error.message);
  }
});

characterInput.addEventListener("change", () => {
  const next = characterInput.value.normalize("NFC");
  if ([...next].length !== 1 || next.codePointAt(0) >= 0xd800 && next.codePointAt(0) <= 0xdfff) {
    characterInput.value = character;
    characterInput.setAttribute("aria-invalid", "true");
    report("Enter exactly one Unicode character.");
    return;
  }
  characterInput.removeAttribute("aria-invalid");
  persistDraft();
  keyboardDrawing = false;
  currentStroke = null;
  character = next;
  characterInput.value = next;
  draftStrokes = project.editor_drafts[next]?.strokes ?? [];
  selectedVariantId = activeRecord().default_variant_id;
  project.active_character = next;
  renderVariants();
  paint();
  scheduleSave();
});
familyInput.addEventListener("input", () => {
  project.metadata.family = familyInput.value;
  scheduleSave();
});

byId("new-project").addEventListener("click", async () => {
  persistDraft();
  if (!await saveCurrentProject()) {
    report("Current project could not be saved; export a backup before starting another.");
    return;
  }
  project = createProject();
  character = "a";
  draftStrokes = [];
  selectedVariantId = null;
  showProject();
  await saveCurrentProject();
  report("New project created.");
});
byId("duplicate-project").addEventListener("click", async () => {
  persistDraft();
  if (!await saveCurrentProject()) {
    report("Current project could not be saved; export a backup before duplicating.");
    return;
  }
  const duplicate = structuredClone(project);
  duplicate.project_id = globalThis.crypto.randomUUID();
  duplicate.metadata.family = `${duplicate.metadata.family} Copy`;
  project = migrateProject(duplicate);
  showProject();
  await saveCurrentProject();
});
byId("delete-project").addEventListener("click", async () => {
  if (!database || !window.confirm(`Delete “${project.metadata.family}” from this browser? Export a JSON backup first if needed.`)) return;
  await deleteProject(project.project_id, database);
  project = createProject();
  character = "a";
  draftStrokes = [];
  selectedVariantId = null;
  showProject();
  await saveCurrentProject();
});
byId("save-local").addEventListener("click", async () => {
  persistDraft();
  report(
    await saveCurrentProject() ? "Project saved in this browser." : "Project could not be saved locally.",
  );
});
byId("export-project").addEventListener("click", () => {
  try {
    persistDraft();
    validateProject(project);
    download(`${safeFilename(project.metadata.family)}.json`, `${JSON.stringify(project, null, 2)}\n`, "application/json");
    report("Portable schema-v7 JSON exported.");
  } catch (error) {
    report(`Export failed: ${error.message}`);
  }
});
for (const format of ["ttf", "otf"]) {
  byId(`export-${format}`).addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      persistDraft();
      validateProject(project);
      report(`Compiling ${format.toUpperCase()} locally in a Web Worker…`);
      const { bytes, report: binaryReport } = await compileFont(structuredClone(project), format);
      const hasAlternates = Object.values(project.characters)
        .some((record) => record.variants.filter((variant) => variant.include !== false && variant.strokes.length).length > 1);
      const shaping = validateContextualAlternates(bytes, hasAlternates);
      const suffix = format === "ttf" ? "TrueType glyf" : "OpenType CFF";
      if (binaryReport.outline_table !== (format === "ttf" ? "glyf" : "CFF")) {
        throw new Error(`Expected ${suffix} outlines; got ${binaryReport.outline_table}.`);
      }
      download(
        `${safeFilename(project.metadata.family)}.${format}`,
        bytes,
        format === "ttf" ? "font/ttf" : "font/otf",
      );
      report(`${format.toUpperCase()} exported · ${suffix} · ${binaryReport.glyph_count} glyphs · HarfBuzz calt passed (${shaping.enabledGlyphIds.join(",")}).`);
    } catch (error) {
      report(`Font export failed: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  });
}
byId("import-project").addEventListener("click", () => byId("project-file").click());
byId("project-file").addEventListener("change", async (event) => {
  const file = event.target.files?.[0];
  event.target.value = "";
  if (!file) return;
  if (file.size > 64 * 1024 * 1024) {
    report("Project exceeds the 64 MiB import limit.");
    return;
  }
  try {
    const incoming = migrateProject(JSON.parse(await file.text()));
    if (database && incoming.project_id === project.project_id
      && !window.confirm("This project ID is already open. Replace the browser copy with this file?")) return;
    persistDraft();
    if (!await saveCurrentProject()) {
      report("Current project could not be saved; export a backup before opening another.");
      return;
    }
    project = incoming;
    showProject();
    await saveCurrentProject();
    report("Project opened and migrated to schema v7.");
  } catch (error) {
    report(`Project could not be opened: ${error.message}`);
  }
});

byId("scan-file").addEventListener("change", async (event) => {
  const file = event.target.files?.[0];
  event.target.value = "";
  if (!file) return;
  if (activeRecord().variants.length >= 5) {
    report("This character already has five samples.", byId("scan-status"));
    return;
  }
  const targetCharacter = character;
  const targetProjectId = project.project_id;
  byId("scan-status").textContent = "Decoding and tracing locally…";
  try {
    const scanned = await prepareScannedImage(file);
    if (targetCharacter !== character || targetProjectId !== project.project_id) {
      throw new Error("Project or character changed during scan import; no sample added.");
    }
    addVariant(project, character, scanned.strokes, "scanned", scanned.source_image);
    project.active_character = character;
    byId("scan-status").textContent = scanned.warnings.length
      ? scanned.warnings.join(" ")
      : `Imported ${scanned.width}×${scanned.height} image · quality ${scanned.quality}.`;
    renderVariants();
    paint();
    scheduleSave();
  } catch (error) {
    byId("scan-status").textContent = error.message;
  }
});

byId("scan-pdf").addEventListener("change", async (event) => {
  const file = event.target.files?.[0];
  event.target.value = "";
  if (!file) return;
  try {
    byId("scan-status").textContent = "Opening PDF locally…";
    scanPdf = await openPdf(file);
    scanPageCount = scanPdf.pages;
    scanProjectId = project.project_id;
    byId("pdf-review").showModal();
    await renderReviewPage(1);
    byId("scan-status").textContent = `${scanPageCount}-page PDF opened locally. Review cells in any page order.`;
  } catch (error) {
    scanPdf = null;
    byId("scan-status").textContent = error.message;
  }
});

byId("close-pdf-review").addEventListener("click", () => byId("pdf-review").close());
byId("pdf-review").addEventListener("close", () => {
  scanPdf = null;
  scanCrop = null;
  scanTraced = null;
  void closePdf().catch(() => {});
});
byId("pdf-page-prev").addEventListener("click", () => {
  void renderReviewPage(Math.max(1, scanPageNumber - 1)).catch((error) => {
    byId("pdf-review-status").textContent = error.message;
  });
});
byId("pdf-page-next").addEventListener("click", () => {
  void renderReviewPage(Math.min(scanPageCount, scanPageNumber + 1)).catch((error) => {
    byId("pdf-review-status").textContent = error.message;
  });
});
byId("pdf-page-number").addEventListener("change", (event) => {
  const page = Number(event.target.value);
  void renderReviewPage(Math.min(scanPageCount, Math.max(1, page))).catch((error) => {
    byId("pdf-review-status").textContent = error.message;
  });
});

const pdfCanvas = byId("pdf-page-canvas");
pdfCanvas.addEventListener("pointerdown", (event) => {
  if (!scanPdf || !event.isPrimary) return;
  event.preventDefault();
  pdfCanvas.setPointerCapture(event.pointerId);
  const bounds = pdfCanvas.getBoundingClientRect();
  const x = Math.round((event.clientX - bounds.left) * pdfCanvas.width / bounds.width);
  const y = Math.round((event.clientY - bounds.top) * pdfCanvas.height / bounds.height);
  scanDrag = [x, y];
  scanCrop = [x, y, x, y];
  scanTraced = null;
  byId("pdf-import-crop").disabled = true;
  updatePdfCropOverlay();
});
pdfCanvas.addEventListener("pointermove", (event) => {
  if (!scanDrag) return;
  const bounds = pdfCanvas.getBoundingClientRect();
  const x = Math.min(pdfCanvas.width, Math.max(0, Math.round((event.clientX - bounds.left) * pdfCanvas.width / bounds.width)));
  const y = Math.min(pdfCanvas.height, Math.max(0, Math.round((event.clientY - bounds.top) * pdfCanvas.height / bounds.height)));
  scanCrop = [
    Math.min(scanDrag[0], x),
    Math.min(scanDrag[1], y),
    Math.max(scanDrag[0], x),
    Math.max(scanDrag[1], y),
  ];
  updatePdfCropOverlay();
});
pdfCanvas.addEventListener("pointerup", () => {
  scanDrag = null;
});
pdfCanvas.addEventListener("pointercancel", () => {
  scanDrag = null;
});
window.addEventListener("resize", updatePdfCropOverlay);
byId("pdf-preview-crop").addEventListener("click", () => {
  try {
    reviewPdfCrop();
  } catch (error) {
    byId("pdf-crop-warning").textContent = error.message;
  }
});
byId("pdf-threshold").addEventListener("input", () => {
  if (scanCrop) {
    try {
      reviewPdfCrop();
    } catch (error) {
      byId("pdf-crop-warning").textContent = error.message;
    }
  }
});
byId("pdf-import-crop").addEventListener("click", () => {
  try {
    if (scanProjectId !== project.project_id) {
      throw new Error("Project changed during PDF review; reopen the PDF before importing.");
    }
    if (!scanTraced) reviewPdfCrop();
    const importedCharacter = byId("pdf-character").value.normalize("NFC");
    if ([...importedCharacter].length !== 1) {
      throw new Error("Enter exactly one Unicode character for this cell.");
    }
    const crop = scanCrop;
    const variant = addVariant(
      project,
      importedCharacter,
      scanTraced.strokes,
      "scanned",
      scanTraced.sourceImage,
    );
    variant.source_pdf_page = scanPageNumber;
    variant.source_page_crop = crop;
    variant.review_crop_box = [0, 0, crop[2] - crop[0], crop[3] - crop[1]];
    character = importedCharacter;
    characterInput.value = character;
    project.active_character = character;
    selectedVariantId = variant.id;
    draftStrokes = project.editor_drafts[character]?.strokes ?? [];
    renderVariants();
    paint();
    scheduleSave();
    byId("scan-status").textContent = `Imported ${character} from PDF page ${scanPageNumber}.`;
    byId("pdf-review-status").textContent = `Imported ${character}, page ${scanPageNumber}. Review another cell or close.`;
  } catch (error) {
    byId("pdf-crop-warning").textContent = error.message;
  }
});

byId("make-template").addEventListener("click", () => {
  try {
    const { manifest, printableHtml } = createTemplate(
      byId("template-characters").value,
      Number(byId("template-variants").value),
      project.project_id,
    );
    project.template_manifests.push(manifest);
    scheduleSave();
    download(`${safeFilename(project.metadata.family)}-template.html`, printableHtml, "text/html");
    report(`Printable A4 template created · ${manifest.page_ids.length} page(s).`);
  } catch (error) {
    report(error.message);
  }
});

function updateConnectionStatus() {
  const offline = !navigator.onLine;
  connectionStatus.textContent = offline
    ? "Offline · local workspace ready"
    : "Local workspace ready";
  connectionStatus.classList.toggle("is-offline", offline);
}
window.addEventListener("online", updateConnectionStatus);
window.addEventListener("offline", updateConnectionStatus);
updateConnectionStatus();

window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  installPrompt = event;
  byId("install-app").hidden = false;
});
byId("install-app").addEventListener("click", async () => {
  if (!installPrompt) return;
  installPrompt.prompt();
  await installPrompt.userChoice;
  installPrompt = null;
  byId("install-app").hidden = true;
});

if ("serviceWorker" in navigator && ["https:", "http:"].includes(location.protocol)) {
  navigator.serviceWorker.register("./sw.js").catch((error) => {
    connectionStatus.textContent = `Offline shell unavailable: ${error.message}`;
  });
}

async function initialize() {
  try {
    database = await openProjectDatabase();
    const projects = await listProjects(database);
    if (projects.length) project = migrateProject(projects[0]);
    else project = createProject();
    showProject();
    await saveCurrentProject();
  } catch (error) {
    connectionStatus.textContent = `Browser storage unavailable: ${error.message}`;
    project = createProject();
    showProject();
  }
}

await initialize();
