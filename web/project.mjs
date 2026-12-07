export const SCHEMA_VERSION = 7;
export const MAX_VARIANTS_PER_CHARACTER = 5;
export const MAX_STROKE_POINTS = 1_000_000;
export const DEFAULT_TRANSFORM = Object.freeze({
  scale_x: 1,
  scale_y: 1,
  offset_x: 0,
  offset_y: 0,
  rotation_degrees: 0,
});

const clone = (value) => JSON.parse(JSON.stringify(value));
const isRecord = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
const scalarLength = (value) => [...value].length;
const setDefault = (record, key, value) => {
  if (!Object.hasOwn(record, key)) record[key] = value;
};
const isScalar = (value) => typeof value === "string" && scalarLength(value) === 1
  && !(value.codePointAt(0) >= 0xd800 && value.codePointAt(0) <= 0xdfff);

export function createProject(name = "Untitled handwriting") {
  return {
    schema_version: SCHEMA_VERSION,
    project_id: globalThis.crypto.randomUUID(),
    metadata: { family: name, style: "Regular", designer: "" },
    characters: {},
    template_manifests: [],
    editor_drafts: {},
    active_character: null,
    kerning_pairs: [],
  };
}

export function migrateProject(source) {
  if (!isRecord(source)) throw new TypeError("Invalid project data");
  const project = clone(source);
  let version = project.schema_version;
  if (!Number.isInteger(version) || version < 1 || version > SCHEMA_VERSION) {
    throw new TypeError("Unsupported or invalid project schema");
  }
  while (version < SCHEMA_VERSION) {
    if (version === 1) {
      setDefault(project, "metadata", {});
      if (!isRecord(project.metadata)) throw new TypeError("Project metadata is invalid");
      setDefault(project.metadata, "style", "Regular");
      setDefault(project.metadata, "designer", "");
      setDefault(project, "template_manifests", []);
      for (const record of Object.values(project.characters ?? {})) {
        for (const variant of record.variants ?? []) {
          setDefault(variant, "include", true);
          setDefault(variant, "advance_width", 800);
          setDefault(variant, "left_bearing", 50);
        }
      }
      project.schema_version = version = 2;
    } else if (version === 2) {
      setDefault(project, "editor_draft", null);
      project.schema_version = version = 3;
    } else if (version === 3) {
      const draft = project.editor_draft ?? null;
      delete project.editor_draft;
      setDefault(project, "editor_drafts", {});
      if (!isRecord(project.editor_drafts)) throw new TypeError("Editor drafts are invalid");
      if (draft !== null) {
        if (!isRecord(draft) || typeof draft.character !== "string") {
          throw new TypeError("Legacy editor draft is invalid");
        }
        project.editor_drafts[draft.character] ??= {
          variant_id: draft.variant_id ?? null,
          strokes: draft.strokes ?? [],
        };
        setDefault(project, "active_character", draft.character);
      } else {
        setDefault(project, "active_character", null);
      }
      project.schema_version = version = 4;
    } else if (version === 4) {
      if (!isRecord(project.characters)) throw new TypeError("Project characters must be an object");
      for (const record of Object.values(project.characters)) {
        for (const variant of record.variants ?? []) setDefault(variant, "review_crop_box", null);
      }
      project.schema_version = version = 5;
    } else if (version === 5) {
      setDefault(project, "kerning_pairs", []);
      project.schema_version = version = 6;
    } else if (version === 6) {
      if (!isRecord(project.characters)) throw new TypeError("Project characters must be an object");
      for (const record of Object.values(project.characters)) {
        for (const variant of record.variants ?? []) {
          const advance = variant.advance_width ?? 800;
          const left = variant.left_bearing ?? 50;
          setDefault(
            variant,
            "right_bearing",
            Number.isInteger(advance) && Number.isInteger(left)
              ? Math.min(50, advance - left - 1) : 50,
          );
          setDefault(variant, "transform", clone(DEFAULT_TRANSFORM));
        }
      }
      project.schema_version = version = 7;
    }
  }
  setDefault(project, "template_manifests", []);
  setDefault(project, "editor_drafts", {});
  setDefault(project, "active_character", null);
  setDefault(project, "kerning_pairs", []);
  validateProject(project);
  return project;
}

export function validateProject(project) {
  if (!isRecord(project) || project.schema_version !== SCHEMA_VERSION) {
    throw new TypeError("Unsupported or invalid project schema");
  }
  if (typeof project.project_id !== "string" || !project.project_id) {
    throw new TypeError("Project ID is invalid");
  }
  if (!isRecord(project.metadata) || typeof project.metadata.family !== "string") {
    throw new TypeError("Project metadata is invalid");
  }
  if (!isRecord(project.characters)) throw new TypeError("Project characters must be an object");
  for (const [character, record] of Object.entries(project.characters)) {
    if (!isScalar(character) || !isRecord(record)) throw new TypeError(`Invalid character key: ${character}`);
    const variants = Object.hasOwn(record, "variants") ? record.variants : [];
    if (!Array.isArray(variants) || variants.length > MAX_VARIANTS_PER_CHARACTER) {
      throw new TypeError(`${character} exceeds the five-variant limit`);
    }
    const ids = variants.map((variant) => variant?.id);
    if (ids.some((id) => typeof id !== "string") || new Set(ids).size !== ids.length) {
      throw new TypeError(`${character} has invalid or duplicate variant IDs`);
    }
    if (variants.length && !ids.includes(record.default_variant_id)) {
      throw new TypeError(`${character} has no valid default variant`);
    }
    for (const variant of variants) {
      if (!isRecord(variant) || !["drawn", "scanned", "imported"].includes(variant.source)) {
        throw new TypeError(`Invalid source for ${character}`);
      }
      validateStrokes(Object.hasOwn(variant, "strokes") ? variant.strokes : [], character);
      for (const key of ["source_image"]) {
        if (key in variant && typeof variant[key] !== "string") throw new TypeError("Invalid source image");
      }
      const sourceBox = variant.source_image_box;
      if (Object.hasOwn(variant, "source_image_box")
        && (!Array.isArray(sourceBox) || sourceBox.length !== 4
          || sourceBox.some((value) => !Number.isInteger(value)))) {
        throw new TypeError("Invalid scanned image crop");
      }
      const reviewBox = variant.review_crop_box;
      if (reviewBox != null && (!Array.isArray(reviewBox) || reviewBox.length !== 4
        || reviewBox.some((value) => !Number.isInteger(value)))) {
        throw new TypeError("Invalid reviewed crop");
      }
      const { advance_width: advance = 800, left_bearing: left = 50, right_bearing: right = 50 } = variant;
      if (!Number.isInteger(advance) || advance <= 0 || !Number.isInteger(left)
        || !Number.isInteger(right) || advance - left - right <= 0) {
        throw new TypeError(`Invalid glyph metrics for ${character}`);
      }
      const transform = Object.hasOwn(variant, "transform") ? variant.transform : DEFAULT_TRANSFORM;
      if (!isRecord(transform) || Object.keys(transform).length !== 5
        || Object.keys(DEFAULT_TRANSFORM).some((key) => !Number.isFinite(transform[key]))) {
        throw new TypeError(`Invalid glyph transform for ${character}`);
      }
      if (!(transform.scale_x >= 0.1 && transform.scale_x <= 10
        && transform.scale_y >= 0.1 && transform.scale_y <= 10
        && Math.abs(transform.offset_x) <= 2000
        && Math.abs(transform.offset_y) <= 2000
        && Math.abs(transform.rotation_degrees) <= 360)) {
        throw new TypeError(`Glyph transform is outside supported bounds for ${character}`);
      }
    }
  }
  if (project.template_manifests != null && !Array.isArray(project.template_manifests)) {
    throw new TypeError("Template manifests are invalid");
  }
  if (Object.hasOwn(project, "editor_drafts")) {
    if (!isRecord(project.editor_drafts)) throw new TypeError("Editor drafts are invalid");
    for (const [character, draft] of Object.entries(project.editor_drafts)) {
      if (!isScalar(character) || !isRecord(draft)) throw new TypeError("Editor draft is invalid");
      if (draft.variant_id != null && typeof draft.variant_id !== "string") {
        throw new TypeError("Editor draft variant ID is invalid");
      }
      validateStrokes(draft.strokes, character);
    }
  }
  if (project.active_character != null && !isScalar(project.active_character)) {
    throw new TypeError("Active editor character is invalid");
  }
  if (Object.hasOwn(project, "kerning_pairs")) {
    if (!Array.isArray(project.kerning_pairs)) throw new TypeError("Kerning pairs are invalid");
    const pairs = new Set();
    for (const pair of project.kerning_pairs) {
      if (!isRecord(pair) || !isScalar(pair.left) || !isScalar(pair.right)
        || !Number.isInteger(pair.value) || pair.value < -1000 || pair.value > 1000) {
        throw new TypeError("Kerning pair is invalid");
      }
      const key = `${pair.left}\u0000${pair.right}`;
      if (pairs.has(key)) throw new TypeError("Duplicate kerning pair");
      pairs.add(key);
    }
  }
  return project;
}

export function validateStrokes(strokes, character = "?") {
  if (!Array.isArray(strokes)) throw new TypeError(`Invalid strokes for ${character}`);
  let pointCount = 0;
  for (const stroke of strokes) {
    if (!Array.isArray(stroke)) throw new TypeError(`Invalid stroke coordinates for ${character}`);
    for (const point of stroke) {
      if (!Array.isArray(point) || ![2, 3].includes(point.length)
        || point.some((value) => !Number.isFinite(value))
        || (point.length === 3 && (point[2] < 0 || point[2] > 1))) {
        throw new TypeError(`Invalid stroke coordinates for ${character}`);
      }
    }
    pointCount += stroke.length;
  }
  if (pointCount > MAX_STROKE_POINTS) throw new TypeError(`${character} exceeds the stroke-point limit`);
}

export function addVariant(project, character, strokes, source = "drawn", sourceImage = null) {
  validateProject(project);
  character = character.normalize("NFC");
  if (!isScalar(character)) throw new TypeError("Use one Unicode code point per character");
  if (!["drawn", "scanned", "imported"].includes(source)) throw new TypeError("Invalid variant source");
  validateStrokes(strokes, character);
  const record = project.characters[character] ??= { variants: [], default_variant_id: null };
  if (record.variants.length >= MAX_VARIANTS_PER_CHARACTER) {
    throw new TypeError(`Maximum of ${MAX_VARIANTS_PER_CHARACTER} variants reached for ${character}`);
  }
  const variant = {
    id: globalThis.crypto.randomUUID(),
    source,
    strokes,
    include: true,
    advance_width: 800,
    left_bearing: 50,
    right_bearing: 50,
    transform: clone(DEFAULT_TRANSFORM),
  };
  if (sourceImage) variant.source_image = sourceImage;
  record.variants.push(variant);
  record.default_variant_id ??= variant.id;
  validateProject(project);
  return variant;
}

export function createTemplate(characters, variantsPerCharacter = 3, projectId = null) {
  if (!Number.isInteger(variantsPerCharacter) || variantsPerCharacter < 1
    || variantsPerCharacter > MAX_VARIANTS_PER_CHARACTER) {
    throw new TypeError("Samples per character must be between one and five");
  }
  const glyphs = [...new Set([...characters.normalize("NFC")])];
  if (!glyphs.length || glyphs.some((character) => !isScalar(character))) {
    throw new TypeError("Enter one or more Unicode characters");
  }
  const width = 2480;
  const height = 3508;
  const cellWidth = 310;
  const cellHeight = 220;
  const margin = 100;
  const labelHeight = 50;
  const columns = Math.max(1, Math.floor((width - 2 * margin) / cellWidth));
  const rows = Math.max(1, Math.floor((height - 2 * margin - labelHeight) / cellHeight));
  const perPage = columns * rows;
  const cellsCount = glyphs.length * variantsPerCharacter;
  const pageCount = Math.ceil(cellsCount / perPage);
  const templateId = globalThis.crypto.randomUUID();
  const pageIds = Array.from({ length: pageCount }, () => globalThis.crypto.randomUUID());
  const markerCenters = [[70, 70], [width - 70, 70], [width - 70, height - 70], [70, height - 70]];
  const markerSizes = [46, 54, 62, 70];
  const cells = [];
  let cellIndex = 0;
  for (const character of glyphs) {
    for (let sample = 1; sample <= variantsPerCharacter; sample += 1) {
      const page = Math.floor(cellIndex / perPage) + 1;
      const cell = cellIndex % perPage;
      const x = margin + (cell % columns) * cellWidth;
      const y = margin + labelHeight + Math.floor(cell / columns) * cellHeight;
      cells.push({
        page,
        cell,
        page_id: pageIds[page - 1],
        character,
        variant: sample,
        box: [x + 10, y + labelHeight + 10, x + cellWidth - 22, y + cellHeight - 18],
        baseline_y: y + labelHeight + Math.floor((cellHeight - labelHeight) * 0.72),
      });
      cellIndex += 1;
    }
  }
  const manifest = {
    template_id: templateId,
    template_version: 1,
    project_id: projectId,
    paper: "A4",
    page_ids: pageIds,
    page_size: [width, height],
    registration_markers: markerCenters,
    registration_marker_sizes: markerSizes,
    cell_grid: { columns, rows, cell_width: cellWidth, cell_height: cellHeight },
    variants_per_character: variantsPerCharacter,
    cells,
  };
  const escapeXml = (value) => value.replaceAll("&", "&amp;").replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&apos;");
  const pages = pageIds.map((pageId, pageIndex) => {
    const pageNumber = pageIndex + 1;
    const markers = markerCenters.map(([x, y], index) => {
      const half = markerSizes[index] / 2;
      return `<rect x="${x - half}" y="${y - half}" width="${markerSizes[index]}" height="${markerSizes[index]}" fill="#111"/>`;
    }).join("");
    const cellSvg = cells.filter((item) => item.page === pageNumber).map((item) => {
      const [x1, y1, x2, y2] = item.box;
      return `<text x="${x1 - 10}" y="${y1 - 7}" font-size="22" font-family="sans-serif">${escapeXml(item.character)} · sample ${item.variant}</text><rect x="${x1}" y="${y1}" width="${x2 - x1}" height="${y2 - y1}" fill="none" stroke="#555" stroke-width="2"/><path d="M${x1 + 2} ${item.baseline_y}H${x2 - 2}" stroke="#bbb"/>`;
    }).join("");
    return `<section class="sheet"><svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" viewBox="0 0 ${width} ${height}"><rect width="${width}" height="${height}" fill="white"/>${markers}<text x="${margin}" y="50" font-size="24" font-family="sans-serif">Inkform v1 · ${templateId} · page ${pageNumber} · ${pageId}</text>${cellSvg}</svg></section>`;
  }).join("");
  const printableHtml = `<!doctype html><html lang="en"><meta charset="utf-8"><title>Inkform printable handwriting template</title><style>@page{size:A4;margin:0}html,body{margin:0;padding:0}.sheet{width:210mm;height:297mm;break-after:page;page-break-after:always}.sheet:last-child{break-after:auto;page-break-after:auto}svg{display:block;width:210mm;height:297mm}@media screen{body{background:#ddd}.sheet{margin:12px auto;background:white;box-shadow:0 2px 12px #777}}</style><body>${pages}</body></html>`;
  return { manifest, printableHtml };
}
