// Decodes the G-code preview off the main thread, so the page never freezes (D28, R15).
// Message in: { buffer: ArrayBuffer }. Out: { ok: true, preview } or { ok: false, error }.
import { decodePreview } from "./formats.js";

self.onmessage = (event) => {
  try {
    const preview = decodePreview(event.data.buffer);
    const transfer = [
      preview.layerZ, preview.layerHeight, preview.layerPathStart, preview.pathType,
      preview.pathWidth, preview.pathStart, preview.xy,
    ].map((a) => a.buffer);
    self.postMessage({ ok: true, preview }, transfer);
  } catch (err) {
    self.postMessage({ ok: false, error: err instanceof Error ? err.message : "bad_format" });
  }
};
