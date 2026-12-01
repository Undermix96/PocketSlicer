// Per-layer G-code viewer (P5, HANDOFF "Prototipo 3", D28, R15). Light on the GPU:
//   - every layer below the detail window is one LineSegments (one draw call, 1 px lines,
//     dimmed type colours), cut with drawRange when the layer changes;
//   - the selected layer and the DETAIL_LAYERS - 1 below it are flat ribbons with the real
//     extrusion width and full type colours, rebuilt on each layer change;
//   - layers above the selected one are not drawn.
import { bedObject, createViewer, parseBedShape, tokenColor } from "./scene.js";

export const DETAIL_LAYERS = 3;

// PrusaSlicer 2.9.7 ;TYPE: names (docs/ENGINE.md §3.7) -> colour token and i18n key suffix.
const TYPE_SLUGS = {
  "External perimeter": "external_perimeter",
  Perimeter: "perimeter",
  "Overhang perimeter": "overhang_perimeter",
  "Internal infill": "internal_infill",
  "Solid infill": "solid_infill",
  "Top solid infill": "top_solid_infill",
  "Bridge infill": "bridge_infill",
  "Gap fill": "gap_fill",
  Ironing: "ironing",
  "Skirt/Brim": "skirt_brim",
  "Support material": "support_material",
  "Support material interface": "support_material_interface",
  "Wipe tower": "wipe_tower",
  Custom: "custom",
};

export function typeSlug(name) {
  return TYPE_SLUGS[name] ?? "other";
}

// Shows a decoded preview (formats.js) in `container`.
// Returns { layerCount, setLayer(index), legend: [{ slug, name, color }], dispose }.
export function showGcode(container, preview, bedShape, label) {
  const viewer = createViewer(container, label);
  const { THREE, scene } = viewer;
  const { types, layerZ, layerPathStart, pathType, pathWidth, pathStart, xy } = preview;
  const layerCount = layerZ.length;
  const background = tokenColor("--viewer-bg");
  const full = types.map((name) => tokenColor(`--viewer-type-${typeSlug(name)}`));
  const dim = full.map((c) => c.clone().lerp(background, 0.55));
  const near = full.map((c) => c.clone().lerp(background, 0.25));

  const bed = parseBedShape(bedShape);
  if (bed) scene.add(bedObject(bed));
  // The camera frames the printed area, not the whole bed.
  const [minX, minY, maxX, maxY] = preview.bounds;
  const box = { minX, minY, maxX, maxY, maxZ: layerCount ? layerZ[layerCount - 1] : 0 };

  // --- lower layers: one LineSegments, segments in layer order -----------------------------
  const layerSegStart = new Uint32Array(layerCount + 1);
  let segments = 0;
  for (let l = 0; l < layerCount; l += 1) {
    layerSegStart[l] = segments;
    for (let p = layerPathStart[l]; p < layerPathStart[l + 1]; p += 1) {
      segments += Math.max(0, pathStart[p + 1] - pathStart[p] - 1);
    }
  }
  layerSegStart[layerCount] = segments;
  const linePos = new Float32Array(segments * 6);
  const lineCol = new Float32Array(segments * 6);
  let k = 0;
  for (let l = 0; l < layerCount; l += 1) {
    const z = layerZ[l];
    for (let p = layerPathStart[l]; p < layerPathStart[l + 1]; p += 1) {
      const c = dim[pathType[p]];
      for (let v = pathStart[p]; v < pathStart[p + 1] - 1; v += 1) {
        linePos.set([xy[v * 2], xy[v * 2 + 1], z, xy[v * 2 + 2], xy[v * 2 + 3], z], k * 6);
        lineCol.set([c.r, c.g, c.b, c.r, c.g, c.b], k * 6);
        k += 1;
      }
    }
  }
  const lineGeometry = new THREE.BufferGeometry();
  lineGeometry.setAttribute("position", new THREE.BufferAttribute(linePos, 3));
  lineGeometry.setAttribute("color", new THREE.BufferAttribute(lineCol, 3));
  const lines = new THREE.LineSegments(
    lineGeometry,
    new THREE.LineBasicMaterial({ vertexColors: true }),
  );
  lines.frustumCulled = false;
  scene.add(lines);

  // --- detail window: flat ribbons ----------------------------------------------------------
  const ribbonMaterial = new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide });
  let ribbons = null;

  function buildRibbons(first, last) {
    let quads = 0;
    for (let p = layerPathStart[first]; p < layerPathStart[last + 1]; p += 1) {
      quads += Math.max(0, pathStart[p + 1] - pathStart[p] - 1);
    }
    const pos = new Float32Array(quads * 12);
    const col = new Float32Array(quads * 12);
    const index = new Uint32Array(quads * 6);
    let q = 0;
    for (let l = first; l <= last; l += 1) {
      const z = layerZ[l];
      const palette = l === last ? full : near;
      for (let p = layerPathStart[l]; p < layerPathStart[l + 1]; p += 1) {
        const half = Math.max(pathWidth[p], 0.1) / 2;
        const c = palette[pathType[p]];
        for (let v = pathStart[p]; v < pathStart[p + 1] - 1; v += 1) {
          const ax = xy[v * 2];
          const ay = xy[v * 2 + 1];
          const bx = xy[v * 2 + 2];
          const by = xy[v * 2 + 3];
          const length = Math.hypot(bx - ax, by - ay) || 1;
          const nx = (-(by - ay) / length) * half;
          const ny = ((bx - ax) / length) * half;
          pos.set(
            [ax + nx, ay + ny, z, ax - nx, ay - ny, z, bx - nx, by - ny, z, bx + nx, by + ny, z],
            q * 12,
          );
          for (let corner = 0; corner < 4; corner += 1) col.set([c.r, c.g, c.b], q * 12 + corner * 3);
          const base = q * 4;
          index.set([base, base + 1, base + 2, base, base + 2, base + 3], q * 6);
          q += 1;
        }
      }
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    geometry.setAttribute("color", new THREE.BufferAttribute(col, 3));
    geometry.setIndex(new THREE.BufferAttribute(index, 1));
    const mesh = new THREE.Mesh(geometry, ribbonMaterial);
    mesh.frustumCulled = false;
    return mesh;
  }

  let current = -1;
  function setLayer(layer) {
    if (!layerCount) return;
    const selected = Math.min(layerCount - 1, Math.max(0, Math.round(layer)));
    if (selected === current) return;
    current = selected;
    const first = Math.max(0, selected - DETAIL_LAYERS + 1);
    lines.geometry.setDrawRange(0, layerSegStart[first] * 2);
    if (ribbons) {
      scene.remove(ribbons);
      ribbons.geometry.dispose();
    }
    ribbons = buildRibbons(first, selected);
    scene.add(ribbons);
    viewer.requestRender();
  }

  const used = new Set(pathType);
  const legend = types
    .map((name, index) => ({ index, name, slug: typeSlug(name), color: `#${full[index].getHexString()}` }))
    .filter((entry) => used.has(entry.index));

  viewer.frame3d(box);
  setLayer(layerCount - 1);
  return {
    layerCount,
    layerZ,
    setLayer,
    legend,
    dispose: () => {
      ribbons?.geometry.dispose();
      ribbonMaterial.dispose();
      viewer.dispose();
    },
  };
}
