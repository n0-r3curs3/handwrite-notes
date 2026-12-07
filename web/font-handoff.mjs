import { validateProject } from "./project.mjs";

const FORMATS = new Set(["ttf", "otf"]);

export function createDesktopFontHandoff(project, format) {
  if (!FORMATS.has(format)) throw new TypeError("Choose TTF or OTF.");
  validateProject(project);
  const family = project.metadata.family || "inkform-project";
  const filename = family.normalize("NFKD").replace(/[^\p{Letter}\p{Number}-]+/gu, "-")
    .replace(/^-+|-+$/g, "").slice(0, 64) || "inkform-project";
  return {
    filename: `${filename}-font-source.json`,
    content: `${JSON.stringify(project, null, 2)}\n`,
    format,
    instructions: `Project source prepared for ${format.toUpperCase()} export. Open this JSON in desktop Inkform, then choose Export ${format.toUpperCase()}.`,
  };
}
