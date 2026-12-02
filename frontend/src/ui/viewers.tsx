// Preact wrappers of the 3D viewers (P5). three.js is loaded on demand (its own chunk), so the
// app slices and downloads even where WebGL or the chunk is unavailable.
import { useEffect, useRef, useState } from "preact/hooks";
import { decodeInWorker, fetchBinary } from "../viewer/load.ts";

export type ViewerStatus = "loading" | "ready" | "no-webgl" | "failed";

interface PlateProps {
  url: string;
  bedShape: string | undefined;
  label: string;
  onStatus: (status: ViewerStatus) => void;
}

export function PlateView({ url, bedShape, label, onStatus }: PlateProps) {
  const ref = useRef<HTMLDivElement>(null);
  const report = useRef(onStatus);
  report.current = onStatus;
  // Not an effect dependency: a language change must not reload and reset the camera.
  const name = useRef(label);
  name.current = label;

  useEffect(() => {
    const abort = new AbortController();
    let view: { dispose: () => void } | null = null;
    (async () => {
      try {
        report.current("loading");
        const [{ webglAvailable }, { showPlate }] = await Promise.all([
          import("../viewer/scene.ts"),
          import("../viewer/plate.ts"),
        ]);
        if (abort.signal.aborted) return;
        if (!webglAvailable()) {
          report.current("no-webgl");
          return;
        }
        const buffer = await fetchBinary(url, abort.signal);
        if (abort.signal.aborted || !ref.current) return;
        view = showPlate(ref.current, buffer, bedShape, name.current);
        report.current("ready");
      } catch {
        if (!abort.signal.aborted) report.current("failed");
      }
    })();
    return () => {
      abort.abort();
      view?.dispose();
    };
  }, [url, bedShape]);

  return <div class="viewer" ref={ref} />;
}

export interface LayerInfo {
  layerCount: number;
  layerZ: Float32Array;
  legend: { name: string; slug: string; color: string }[];
}

interface LayerProps {
  url: string;
  bedShape: string | undefined;
  label: string;
  /** 1-based; null = top layer */
  layer: number | null;
  onStatus: (status: ViewerStatus) => void;
  onLoaded: (info: LayerInfo) => void;
}

export function LayerView({ url, bedShape, label, layer, onStatus, onLoaded }: LayerProps) {
  const ref = useRef<HTMLDivElement>(null);
  const callbacks = useRef({ onStatus, onLoaded });
  callbacks.current = { onStatus, onLoaded };
  const name = useRef(label);
  name.current = label;
  const [view, setView] = useState<{ setLayer: (index: number) => void; layerCount: number }>();

  useEffect(() => {
    const abort = new AbortController();
    let shown: { dispose: () => void } | null = null;
    setView(undefined);
    (async () => {
      try {
        callbacks.current.onStatus("loading");
        const [{ webglAvailable }, { showGcode }] = await Promise.all([
          import("../viewer/scene.ts"),
          import("../viewer/gcode.ts"),
        ]);
        if (abort.signal.aborted) return;
        if (!webglAvailable()) {
          callbacks.current.onStatus("no-webgl");
          return;
        }
        const preview = await decodeInWorker(await fetchBinary(url, abort.signal));
        if (abort.signal.aborted || !ref.current) return;
        const gcode = showGcode(ref.current, preview, bedShape, name.current);
        shown = gcode;
        setView(gcode);
        callbacks.current.onLoaded(gcode);
        callbacks.current.onStatus("ready");
      } catch {
        if (!abort.signal.aborted) callbacks.current.onStatus("failed");
      }
    })();
    return () => {
      abort.abort();
      shown?.dispose();
    };
  }, [url, bedShape]);

  // One rebuild per frame at most while the slider is dragged (R15).
  useEffect(() => {
    if (!view) return;
    const frame = requestAnimationFrame(() => view.setLayer((layer ?? view.layerCount) - 1));
    return () => cancelAnimationFrame(frame);
  }, [view, layer]);

  return <div class="viewer" ref={ref} />;
}
