// Fetching and decoding of the viewer data, apart from drawing.
import type { Preview } from "./formats.ts";

export function decodeInWorker(buffer: ArrayBuffer): Promise<Preview> {
  return new Promise((resolve, reject) => {
    const worker = new Worker(new URL("./preview.worker.ts", import.meta.url), { type: "module" });
    worker.onmessage = (event) => {
      worker.terminate();
      if (event.data.ok) resolve(event.data.preview as Preview);
      else reject(new Error(event.data.error));
    };
    worker.onerror = (event) => {
      worker.terminate();
      reject(new Error(event.message || "worker_failed"));
    };
    worker.postMessage({ buffer }, [buffer]);
  });
}

export async function fetchBinary(url: string, signal?: AbortSignal): Promise<ArrayBuffer> {
  const res = await fetch(url, { signal });
  if (!res.ok) throw new Error(`http_${res.status}`);
  return res.arrayBuffer();
}
