export const STATIC_ASSETS = Object.freeze([
  "./",
  "./index.html",
  "./styles.css",
  "./app.mjs",
  "./project.mjs",
  "./storage.mjs",
  "./image-processing.mjs",
  "./font-handoff.mjs",
  "./font-export.mjs",
  "./font-export-worker.mjs",
  "./browser-font-export.py",
  "./font-shaping.mjs",
  "./pdf-scan.mjs",
  "./asset-routes.mjs",
  "./vendor/asset-manifest.json",
  "./manifest.webmanifest",
  "./icon.svg",
  "./sw.js",
  "./sw-assets.js",
]);

export function resolveStaticAsset(pathname) {
  const path = pathname.replace(/\/+$/, "") || "/";
  const routes = new Map([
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
  return routes.get(path) ?? null;
}
