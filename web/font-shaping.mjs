import * as hb from "./vendor/harfbuzz/index.mjs";

export function shapeFont(bytes, text, contextualAlternates = true) {
  const blob = new hb.Blob(bytes);
  const face = new hb.Face(blob);
  const font = new hb.Font(face);
  const buffer = new hb.Buffer();
  buffer.addText(text);
  buffer.guessSegmentProperties();
  hb.shape(font, buffer, [
    new hb.Feature("calt", contextualAlternates ? 1 : 0),
    new hb.Feature("rand", 0),
  ]);
  return buffer.getGlyphInfos().map((glyph) => glyph.codepoint);
}

export function validateContextualAlternates(bytes, expectedAlternates = true) {
  const enabled = shapeFont(bytes, "aaaaaaa", true);
  const disabled = shapeFont(bytes, "aaaaaaa", false);
  const invalid = enabled.length !== 7 || disabled.length !== 7
    || (expectedAlternates && (new Set(enabled).size < 2 || new Set(disabled).size !== 1))
    || (!expectedAlternates && enabled.some((glyph, index) => glyph !== disabled[index]));
  if (invalid) {
    throw new Error("Generated font failed HarfBuzz contextual-alternate verification");
  }
  return { enabledGlyphIds: enabled, disabledGlyphIds: disabled };
}
