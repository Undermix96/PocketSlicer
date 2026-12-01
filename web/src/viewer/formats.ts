// Decoders of the binary viewer formats built by the backend (D28). No imports and only erasable
// types, so the preview worker bundles it and Node runs it as is in the tests. Formats:
// src/pocketslicer/domain/plate.py (mesh) and domain/gcode_preview.py (preview), version 1,
// little-endian.

export interface MeshPart {
  /** x, y, z in mm */
  positions: Float32Array<ArrayBuffer>;
  indices: Uint32Array<ArrayBuffer>;
}

export interface Preview {
  /** PrusaSlicer ;TYPE: names */
  types: string[];
  layerZ: Float32Array<ArrayBuffer>;
  layerHeight: Float32Array<ArrayBuffer>;
  /** layers + 1 entries: index of the first path of each layer */
  layerPathStart: Uint32Array<ArrayBuffer>;
  pathType: Uint8Array<ArrayBuffer>;
  /** mm */
  pathWidth: Float32Array<ArrayBuffer>;
  /** paths + 1 entries: index of the first vertex of each path */
  pathStart: Uint32Array<ArrayBuffer>;
  /** x, y in mm of every vertex */
  xy: Float32Array<ArrayBuffer>;
  /** minX, minY, maxX, maxY */
  bounds: [number, number, number, number];
}

const decoder = new TextDecoder("ascii");

function expectMagic(view: DataView, magic: string): void {
  for (let i = 0; i < 4; i += 1) {
    if (view.getUint8(i) !== magic.charCodeAt(i)) throw new Error("bad_format");
  }
}

export function decodeMesh(buffer: ArrayBuffer): MeshPart[] {
  const view = new DataView(buffer);
  expectMagic(view, "PSPM");
  if (view.getUint16(4, true) !== 1) throw new Error("bad_version");
  const parts = view.getUint32(6, true);
  let pos = 10;
  const out: MeshPart[] = [];
  for (let p = 0; p < parts; p += 1) {
    const vertexCount = view.getUint32(pos, true);
    const triangleCount = view.getUint32(pos + 4, true);
    pos += 8;
    // slice() copies, so the typed arrays are aligned whatever the offset.
    const positions = new Float32Array(buffer.slice(pos, pos + vertexCount * 12));
    pos += vertexCount * 12;
    const indices = new Uint32Array(buffer.slice(pos, pos + triangleCount * 12));
    pos += triangleCount * 12;
    for (let i = 0; i < indices.length; i += 1) {
      if (indices[i] >= vertexCount) throw new Error("bad_format");
    }
    out.push({ positions, indices });
  }
  if (pos !== buffer.byteLength) throw new Error("bad_format");
  return out;
}

export function decodePreview(buffer: ArrayBuffer): Preview {
  const view = new DataView(buffer);
  expectMagic(view, "PSGP");
  if (view.getUint16(4, true) !== 1) throw new Error("bad_version");
  const ox = view.getFloat32(6, true);
  const oy = view.getFloat32(10, true);
  const step = view.getFloat32(14, true);
  const bounds = [18, 22, 26, 30].map((o) => view.getFloat32(o, true)) as Preview["bounds"];
  let pos = 34;
  const typeCount = view.getUint8(pos);
  pos += 1;
  const types: string[] = [];
  for (let t = 0; t < typeCount; t += 1) {
    const length = view.getUint8(pos);
    types.push(decoder.decode(new Uint8Array(buffer, pos + 1, length)));
    pos += 1 + length;
  }
  const layerCount = view.getUint32(pos, true);
  pos += 4;
  // First pass: counts, so the arrays are allocated once.
  let paths = 0;
  let vertices = 0;
  let scan = pos;
  for (let l = 0; l < layerCount; l += 1) {
    const count = view.getUint32(scan + 8, true);
    scan += 12;
    for (let p = 0; p < count; p += 1) {
      const n = view.getUint32(scan + 3, true);
      scan += 7 + n * 4;
      paths += 1;
      vertices += n;
    }
  }
  if (scan !== buffer.byteLength) throw new Error("bad_format");
  const layerZ = new Float32Array(layerCount);
  const layerHeight = new Float32Array(layerCount);
  const layerPathStart = new Uint32Array(layerCount + 1);
  const pathType = new Uint8Array(paths);
  const pathWidth = new Float32Array(paths);
  const pathStart = new Uint32Array(paths + 1);
  const xy = new Float32Array(vertices * 2);
  let path = 0;
  let vertex = 0;
  for (let l = 0; l < layerCount; l += 1) {
    layerZ[l] = view.getFloat32(pos, true);
    layerHeight[l] = view.getFloat32(pos + 4, true);
    const count = view.getUint32(pos + 8, true);
    pos += 12;
    layerPathStart[l] = path;
    for (let p = 0; p < count; p += 1) {
      pathType[path] = view.getUint8(pos);
      if (pathType[path] >= typeCount) throw new Error("bad_format");
      pathWidth[path] = view.getUint16(pos + 1, true) / 1000;
      const n = view.getUint32(pos + 3, true);
      pos += 7;
      pathStart[path] = vertex;
      for (let v = 0; v < n; v += 1) {
        xy[vertex * 2] = ox + view.getUint16(pos, true) * step;
        xy[vertex * 2 + 1] = oy + view.getUint16(pos + 2, true) * step;
        pos += 4;
        vertex += 1;
      }
      path += 1;
    }
  }
  layerPathStart[layerCount] = path;
  pathStart[paths] = vertex;
  return { types, layerZ, layerHeight, layerPathStart, pathType, pathWidth, pathStart, xy, bounds };
}
