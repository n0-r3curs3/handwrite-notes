export const MAX_IMAGE_BYTES = 25 * 1024 * 1024;
export const MAX_IMAGE_PIXELS = 20_000_000;
export const MAX_RASTER_SIDE = 256;

export function traceLuminance(width, height, rgba, threshold = 180) {
  if (!Number.isInteger(width) || !Number.isInteger(height) || width < 1 || height < 1
    || width * height > MAX_IMAGE_PIXELS || rgba.length !== width * height * 4) {
    throw new TypeError("Invalid or oversized image pixels");
  }
  if (!Number.isInteger(threshold) || threshold < 0 || threshold > 255) {
    throw new TypeError("Threshold must be between zero and 255");
  }
  const gray = new Uint8Array(width * height);
  let low = 255;
  let high = 0;
  for (let pixel = 0; pixel < gray.length; pixel += 1) {
    const offset = pixel * 4;
    const luminance = Math.round(
      rgba[offset] * 0.299 + rgba[offset + 1] * 0.587 + rgba[offset + 2] * 0.114,
    );
    gray[pixel] = luminance;
    low = Math.min(low, luminance);
    high = Math.max(high, luminance);
  }
  if (high - low < 6) return { strokes: [], warnings: ["No handwriting detected"], quality: 0 };
  let inkPixels = 0;
  let touchesEdge = false;
  const strokes = [];
  for (let y = 0; y < height; y += 1) {
    let start = -1;
    for (let x = 0; x <= width; x += 1) {
      const pixelIndex = y * width + x;
      const luminance = x < width
        ? Math.round(((gray[pixelIndex] - low) * 255) / (high - low)) : 255;
      const ink = x < width && luminance < threshold;
      if (ink) {
        inkPixels += 1;
        touchesEdge ||= x === 0 || y === 0 || x === width - 1 || y === height - 1;
      }
      if (ink && start < 0) start = x;
      else if (!ink && start >= 0) {
        strokes.push([
          [start / width, y / height],
          [x / width, y / height],
          [x / width, (y + 1) / height],
          [start / width, (y + 1) / height],
        ]);
        start = -1;
      }
    }
  }
  const warnings = [];
  if (!strokes.length) warnings.push("No handwriting detected");
  if (touchesEdge) warnings.push("Ink touches crop edge; handwriting may be clipped");
  const ratio = inkPixels / (width * height);
  if (ratio > 0.35) warnings.push("High ink coverage; crop may include printed marks or noise");
  const quality = strokes.length
    ? Math.round(Math.max(0, Math.min(1, 1 - Math.abs(ratio - 0.12) * 2.5)) * 100) / 100
    : 0;
  return { strokes, warnings, quality };
}

function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let offset = 0; offset < bytes.length; offset += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000));
  }
  return btoa(binary);
}

export async function prepareScannedImage(file) {
  if (!file || !["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
    throw new TypeError("Choose a PNG, JPEG, or WebP image. PDF import is not supported here.");
  }
  if (file.size > MAX_IMAGE_BYTES) throw new TypeError("Image exceeds the 25 MiB import limit");
  const bitmap = await createImageBitmap(file);
  try {
    if (bitmap.width * bitmap.height > MAX_IMAGE_PIXELS) {
      throw new TypeError("Image exceeds the 20-megapixel import limit");
    }
    const scale = Math.min(MAX_RASTER_SIDE / bitmap.width, MAX_RASTER_SIDE / bitmap.height, 1);
    const width = Math.max(1, Math.round(bitmap.width * scale));
    const height = Math.max(1, Math.round(bitmap.height * scale));
    const canvas = typeof OffscreenCanvas === "function"
      ? new OffscreenCanvas(width, height) : Object.assign(document.createElement("canvas"), { width, height });
    const context = canvas.getContext("2d", { willReadFrequently: true });
    context.fillStyle = "#fff";
    context.fillRect(0, 0, width, height);
    context.drawImage(bitmap, 0, 0, width, height);
    const pixels = context.getImageData(0, 0, width, height);
    const traced = traceLuminance(width, height, pixels.data);
    return {
      ...traced,
      source_image: arrayBufferToBase64(await file.arrayBuffer()),
      width: bitmap.width,
      height: bitmap.height,
    };
  } finally {
    bitmap.close();
  }
}
