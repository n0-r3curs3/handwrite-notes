import { validateProject } from "./project.mjs";

let worker;
let requestId = 0;
const pending = new Map();

function getWorker() {
  worker ??= new Worker("./font-export-worker.mjs", { type: "module" });
  worker.addEventListener("message", ({ data }) => {
    const promise = pending.get(data.id);
    if (!promise) return;
    pending.delete(data.id);
    if (data.error) promise.reject(new Error(data.error));
    else promise.resolve({ bytes: new Uint8Array(data.bytes), report: data.report });
  });
  worker.addEventListener("error", (event) => {
    for (const promise of pending.values()) promise.reject(new Error(event.message));
    pending.clear();
    worker.terminate();
    worker = null;
  });
  return worker;
}

export async function compileFont(project, format) {
  validateProject(project);
  if (!["ttf", "otf"].includes(format)) throw new TypeError("Choose TTF or OTF.");
  const id = ++requestId;
  const result = new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
  getWorker().postMessage({ id, project, format });
  return result;
}
