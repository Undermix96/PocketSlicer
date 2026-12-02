// Plate viewer (P5, D27): the parts where the app arranged them, on the printer's bed.
// The mesh comes from GET /api/jobs/{id}/plate (binary, D28).
import * as THREE from "three";
import { decodeMesh } from "./formats.ts";
import { bedObject, createViewer, parseBedShape, tokenColor } from "./scene.ts";

/** Shows the plate in `container`. Throws "bad_format" on unreadable data. */
export function showPlate(
  container: HTMLElement,
  meshBuffer: ArrayBuffer,
  bedShape: string | undefined,
  label: string,
) {
  const parts = decodeMesh(meshBuffer);
  const viewer = createViewer(container, label);
  const { scene } = viewer;
  const bed = parseBedShape(bedShape);
  // The camera frames the parts (small parts on a large bed stay readable on a phone).
  const box = { minX: Infinity, maxX: -Infinity, minY: Infinity, maxY: -Infinity, maxZ: 0 };
  if (bed) scene.add(bedObject(bed));
  const colors = [tokenColor("--viewer-part-1"), tokenColor("--viewer-part-2")];
  parts.forEach((part, index) => {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(part.positions, 3));
    geometry.setIndex(new THREE.BufferAttribute(part.indices, 1));
    geometry.computeVertexNormals();
    geometry.computeBoundingBox();
    const material = new THREE.MeshStandardMaterial({
      color: colors[index % colors.length],
      roughness: 0.7,
      metalness: 0.0,
      flatShading: true,
    });
    scene.add(new THREE.Mesh(geometry, material));
    const b = geometry.boundingBox!;
    box.minX = Math.min(box.minX, b.min.x);
    box.maxX = Math.max(box.maxX, b.max.x);
    box.minY = Math.min(box.minY, b.min.y);
    box.maxY = Math.max(box.maxY, b.max.y);
    box.maxZ = Math.max(box.maxZ, b.max.z);
  });
  // Some room around the parts, so the bed edge stays in view.
  const pad = Math.max(box.maxX - box.minX, box.maxY - box.minY, 20) * 0.3;
  viewer.frame3d({
    minX: box.minX - pad,
    maxX: box.maxX + pad,
    minY: box.minY - pad,
    maxY: box.maxY + pad,
    maxZ: box.maxZ,
  });
  return { dispose: viewer.dispose, partCount: parts.length };
}
