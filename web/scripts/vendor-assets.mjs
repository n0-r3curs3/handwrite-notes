import { createHash } from "node:crypto";
import { copyFile, mkdir, readFile, readdir, rm, writeFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const modules = join(root, "node_modules");
const vendor = join(root, "vendor");
const pyodideVersion = "0.27.7";
const fonttoolsPackage = "fonttools-4.51.0-py3-none-any.whl";
const fonttoolsSha256 = "0c9a46b9246333de02d0fe02c0580840d7136744121f256a870218ed7482b607";

async function copy(source, target) {
  await mkdir(dirname(target), { recursive: true });
  await copyFile(source, target);
}

async function copyDirectory(source, target) {
  await rm(target, { recursive: true, force: true });
  await mkdir(dirname(target), { recursive: true });
  const { cp } = await import("node:fs/promises");
  await cp(source, target, { recursive: true });
}

await rm(vendor, { recursive: true, force: true });
await mkdir(vendor, { recursive: true });
await mkdir(join(vendor, "pdfjs"), { recursive: true });
for (const asset of ["pdf.mjs", "pdf.worker.mjs"]) {
  await copy(join(modules, "pdfjs-dist", "build", asset), join(vendor, "pdfjs", asset));
}
await copyDirectory(join(modules, "pdfjs-dist", "cmaps"), join(vendor, "pdfjs", "cmaps"));
await copyDirectory(join(modules, "pdfjs-dist", "standard_fonts"), join(vendor, "pdfjs", "standard_fonts"));
await mkdir(join(vendor, "pyodide"), { recursive: true });
for (const asset of ["pyodide.mjs", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) {
  await copy(join(modules, "pyodide", asset), join(vendor, "pyodide", asset));
}
await mkdir(join(vendor, "harfbuzz"), { recursive: true });
for (const asset of ["index.mjs", "harfbuzz.js", "harfbuzz.wasm"]) {
  await copy(join(modules, "harfbuzzjs", "dist", asset), join(vendor, "harfbuzz", asset));
}
await copy(
  join(modules, "pdfjs-dist", "LICENSE"),
  join(vendor, "licenses", "PDFJS-LICENSE"),
);
await copy(
  join(modules, "harfbuzzjs", "LICENSE"),
  join(vendor, "licenses", "HARFBUZZ-LICENSE"),
);

const wheelPath = join(vendor, "pyodide", fonttoolsPackage);
const response = await fetch(
  `https://cdn.jsdelivr.net/pyodide/v${pyodideVersion}/full/${fonttoolsPackage}`,
);
if (!response.ok) throw new Error(`Could not fetch pinned Pyodide FontTools wheel: ${response.status}`);
const wheel = Buffer.from(await response.arrayBuffer());
if (createHash("sha256").update(wheel).digest("hex") !== fonttoolsSha256) {
  throw new Error("Pinned Pyodide FontTools wheel checksum mismatch");
}
await writeFile(wheelPath, wheel);
const pyodideLicense = await fetch(
  "https://raw.githubusercontent.com/pyodide/pyodide/0.27.7/LICENSE",
);
if (!pyodideLicense.ok) throw new Error(`Could not fetch Pyodide license: ${pyodideLicense.status}`);
await writeFile(join(vendor, "licenses", "PYODIDE-LICENSE"), await pyodideLicense.text());

const pyodideLock = JSON.parse(await readFile(join(vendor, "pyodide", "pyodide-lock.json"), "utf8"));
if (pyodideLock.info.version !== pyodideVersion
  || pyodideLock.packages.fonttools.version !== "4.51.0") {
  throw new Error("Vendored Pyodide runtime does not match pinned runtime contract");
}
async function listFiles(directory) {
  const entries = await readdir(directory, { withFileTypes: true });
  const nested = await Promise.all(entries.map((entry) => {
    const path = join(directory, entry.name);
    return entry.isDirectory() ? listFiles(path) : [path.slice(vendor.length + 1)];
  }));
  return nested.flat();
}
await writeFile(join(vendor, "asset-manifest.json"), `${JSON.stringify(await listFiles(vendor), null, 2)}\n`);
console.log(`Vendored local PDF.js, Pyodide ${pyodideVersion}, FontTools 4.51.0, and HarfBuzz.`);
