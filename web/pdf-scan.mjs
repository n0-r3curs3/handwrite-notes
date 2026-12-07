import * as pdfjs from "./vendor/pdfjs/pdf.mjs";

pdfjs.GlobalWorkerOptions.workerSrc = new URL("./vendor/pdfjs/pdf.worker.mjs", import.meta.url).href;
let documentProxy;

export async function openPdf(file) {
  if (file.type !== "application/pdf" || file.size > 25 * 1024 * 1024) {
    throw new TypeError("Choose a PDF no larger than 25 MiB.");
  }
  if (documentProxy) await documentProxy.destroy();
  const data = new Uint8Array(await file.arrayBuffer());
  const task = pdfjs.getDocument({
    data,
    cMapUrl: new URL("./vendor/pdfjs/cmaps/", import.meta.url).href,
    cMapPacked: true,
    standardFontDataUrl: new URL("./vendor/pdfjs/standard_fonts/", import.meta.url).href,
    useWorkerFetch: false,
    isEvalSupported: false,
  });
  documentProxy = await task.promise;
  if (documentProxy.numPages > 30) {
    await documentProxy.destroy();
    documentProxy = null;
    throw new Error("PDF exceeds the 30-page review limit.");
  }
  return { pages: documentProxy.numPages };
}

export async function renderPdfPage(pageNumber, canvas) {
  if (!documentProxy) throw new Error("Open PDF before rendering pages.");
  const page = await documentProxy.getPage(pageNumber);
  const initial = page.getViewport({ scale: 1 });
  const scale = Math.min(1800 / initial.width, 1800 / initial.height, 1);
  const viewport = page.getViewport({ scale });
  canvas.width = Math.ceil(viewport.width);
  canvas.height = Math.ceil(viewport.height);
  const context = canvas.getContext("2d", { willReadFrequently: true });
  await page.render({ canvasContext: context, viewport }).promise;
  return { width: canvas.width, height: canvas.height, page: pageNumber };
}

export async function closePdf() {
  if (documentProxy) await documentProxy.destroy();
  documentProxy = null;
}
