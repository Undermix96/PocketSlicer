// Decodes the G-code preview off the main thread, so the page never freezes (D28, R15).
// Message in: { buffer: ArrayBuffer }. Out: { ok: true, preview } or { ok: false, error }.
import { decodePreview } from "./formats.ts";

const scope = self as unknown as {
  onmessage: (event: MessageEvent<{ buffer: ArrayBuffer }>) => void;
  postMessage: (message: unknown, transfer?: Transferable[]) => void;
};

scope.onmessage = (event) => {
  try {
    const preview = decodePreview(event.data.buffer);
    const transfer = [
      preview.layerZ,
      preview.layerHeight,
      preview.layerPathStart,
      preview.pathType,
      preview.pathWidth,
      preview.pathStart,
      preview.xy,
    ].map((a) => a.buffer);
    scope.postMessage({ ok: true, preview }, transfer);
  } catch (err) {
    scope.postMessage({ ok: false, error: err instanceof Error ? err.message : "bad_format" });
  }
};
