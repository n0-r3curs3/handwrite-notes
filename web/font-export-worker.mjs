import { loadPyodide } from "./vendor/pyodide/pyodide.mjs";

let runtime;

async function initialize() {
  runtime ??= (async () => {
    const pyodide = await loadPyodide({
      indexURL: new URL("./vendor/pyodide/", import.meta.url).href,
    });
    await pyodide.loadPackage("fonttools");
    const source = await (await fetch("./browser-font-export.py")).text();
    pyodide.FS.writeFile("/home/pyodide/browser_font_export.py", source);
    pyodide.runPython("import sys; sys.path.insert(0, '/home/pyodide')");
    return pyodide;
  })();
  return runtime;
}

self.addEventListener("message", async ({ data }) => {
  const { id, project, format } = data;
  try {
    const pyodide = await initialize();
    pyodide.globals.set("project_json", JSON.stringify(project));
    pyodide.globals.set("font_format", format);
    const result = pyodide.runPython(
      "from browser_font_export import compile_font; compile_font(project_json, font_format)",
    );
    try {
      const [bytes, report] = result.toJs({ dict_converter: Object.fromEntries });
      const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
      self.postMessage({ id, bytes: buffer, report }, [buffer]);
    } finally {
      result.destroy();
    }
  } catch (error) {
    self.postMessage({ id, error: error.message || String(error) });
  }
});
