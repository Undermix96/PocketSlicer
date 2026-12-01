// Page side of the viewers (P5): fetches the binary data, runs the decoder worker, wires the
// layer slider and the legend. app.js loads this module on demand with import(), so a browser
// without module or WebGL support still slices and downloads (fallback message).
import { webglAvailable } from "./scene.js";

let plateView = null;
let gcodeView = null;
// Request tokens: a slower, older request never replaces the view of a newer one.
let plateRequest = 0;
let gcodeRequest = 0;

const $ = (id) => document.getElementById(id);

export function viewersAvailable() {
  return webglAvailable();
}

export function clearPlate() {
  plateRequest += 1;
  plateView?.dispose();
  plateView = null;
  $("plate-view").hidden = true;
}

export function clearGcode() {
  gcodeRequest += 1; // a preview still loading is dropped
  gcodeView?.dispose();
  gcodeView = null;
  $("gcode-block").hidden = true;
  $("layer").oninput = null;
}

// Returns true when shown (or when a newer request took over); false or a throw means failure.
export async function showPlateView(jobId, bedShape, tr) {
  const request = ++plateRequest;
  const container = $("plate-view");
  let buffer;
  let showPlate;
  try {
    ({ showPlate } = await import("./plate.js"));
    const res = await fetch(`/api/jobs/${jobId}/plate`);
    if (request !== plateRequest) return true;
    if (!res.ok) {
      container.hidden = true; // never an empty box
      return false;
    }
    buffer = await res.arrayBuffer();
  } catch (err) {
    if (request !== plateRequest) return true; // a newer request owns the view
    container.hidden = true;
    throw err;
  }
  if (request !== plateRequest) return true;
  plateView?.dispose();
  plateView = null;
  container.hidden = false; // the renderer needs a sized container
  try {
    plateView = showPlate(container, buffer, bedShape, tr("plate_title"));
  } catch (err) {
    container.hidden = true; // never an empty box
    throw err;
  }
  return true;
}

function decodeInWorker(buffer) {
  return new Promise((resolve, reject) => {
    const worker = new Worker(new URL("./preview-worker.js", import.meta.url), { type: "module" });
    worker.onmessage = (event) => {
      worker.terminate();
      if (event.data.ok) resolve(event.data.preview);
      else reject(new Error(event.data.error));
    };
    worker.onerror = (event) => {
      worker.terminate();
      reject(new Error(event.message || "worker_failed"));
    };
    worker.postMessage({ buffer }, [buffer]);
  });
}

export async function showGcodeView(jobId, bedShape, tr, formatZ) {
  const request = ++gcodeRequest;
  const { showGcode, typeSlug } = await import("./gcode.js");
  if (request !== gcodeRequest) return true;
  $("gcode-block").hidden = false;
  $("layer-label").textContent = tr("gcode_loading");
  let res;
  try {
    res = await fetch(`/api/jobs/${jobId}/preview`);
  } catch (err) {
    if (request !== gcodeRequest) return true; // a newer request owns the view
    $("gcode-block").hidden = true;
    throw err;
  }
  if (request !== gcodeRequest) return true;
  if (!res.ok) {
    $("gcode-block").hidden = true;
    return false;
  }
  let preview;
  try {
    preview = await decodeInWorker(await res.arrayBuffer());
  } catch (err) {
    if (request !== gcodeRequest) return true;
    $("gcode-block").hidden = true;
    throw err;
  }
  if (request !== gcodeRequest) return true; // settings changed meanwhile
  gcodeView?.dispose();
  gcodeView = null;
  let view;
  try {
    view = showGcode($("gcode-view"), preview, bedShape, tr("gcode_title"));
  } catch (err) {
    $("gcode-block").hidden = true;
    throw err;
  }
  gcodeView = view;
  const slider = $("layer");
  slider.min = "1";
  slider.max = String(Math.max(1, view.layerCount));
  slider.value = slider.max;
  slider.disabled = view.layerCount === 0;
  const update = () => {
    if (gcodeView !== view) return; // disposed meanwhile
    const n = Number(slider.value);
    view.setLayer(n - 1);
    $("layer-label").textContent = view.layerCount
      ? tr("layer_label", { n, total: view.layerCount, z: formatZ(view.layerZ[n - 1]) })
      : "";
  };
  // One rebuild per frame at most while the slider is dragged (R15).
  let pending = 0;
  slider.oninput = () => {
    if (!pending) {
      pending = requestAnimationFrame(() => {
        pending = 0;
        update();
      });
    }
  };
  $("layer-down").onclick = () => {
    slider.value = String(Number(slider.value) - 1);
    update();
  };
  $("layer-up").onclick = () => {
    slider.value = String(Number(slider.value) + 1);
    update();
  };
  const legend = $("legend");
  legend.setAttribute("aria-label", tr("legend_title"));
  legend.replaceChildren(
    ...view.legend.map((entry) => {
      const li = document.createElement("li");
      const swatch = document.createElement("span");
      swatch.className = "swatch";
      swatch.style.background = entry.color;
      swatch.setAttribute("aria-hidden", "true");
      const slug = typeSlug(entry.name);
      // Known types are translated; anything else shows the engine's own name (as text).
      li.append(swatch, document.createTextNode(slug === "other" ? entry.name : tr(`type_${slug}`)));
      return li;
    }),
  );
  update();
  return true;
}
