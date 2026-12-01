// Shared three.js setup for the plate and G-code viewers (D43). Renders on demand (only when the
// camera or the content changes), so an idle viewer costs the phone's GPU nothing.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

let webgl: boolean | undefined;

/**
 * Probed once, and the probe's context given back at once: a browser keeps only a few WebGL
 * contexts, and leaked ones blank a viewer that is still on screen.
 */
export function webglAvailable(): boolean {
  if (webgl === undefined) {
    try {
      const canvas = document.createElement("canvas");
      const context = canvas.getContext("webgl2") || canvas.getContext("webgl");
      webgl = Boolean(context);
      context?.getExtension("WEBGL_lose_context")?.loseContext();
    } catch {
      webgl = false;
    }
  }
  return webgl;
}

/** A colour design token (CSS custom property) as a THREE.Color; colours live in tokens.css. */
export function tokenColor(name: string, fallback = "#808080"): THREE.Color {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return new THREE.Color(value || fallback);
}

export type BedPoints = [number, number][];

export interface Box {
  minX: number;
  maxX: number;
  minY: number;
  maxY: number;
  maxZ?: number;
}

/** Bed outline from the printer's bed_shape ("0x0,220x0,220x220,0x220"). */
export function parseBedShape(text: string | undefined): BedPoints | null {
  const points = String(text ?? "")
    .split(",")
    .map((p) => p.trim().split("x").map(Number))
    .filter((p): p is [number, number] => p.length === 2 && p.every(Number.isFinite));
  return points.length >= 3 ? points : null;
}

export function bedObject(points: BedPoints): THREE.Group {
  const group = new THREE.Group();
  const shape = new THREE.Shape(points.map(([x, y]) => new THREE.Vector2(x, y)));
  const fill = new THREE.Mesh(
    new THREE.ShapeGeometry(shape),
    new THREE.MeshBasicMaterial({ color: tokenColor("--viewer-bed"), side: THREE.DoubleSide }),
  );
  fill.position.z = -0.05;
  group.add(fill);
  const outline = new THREE.LineLoop(
    new THREE.BufferGeometry().setFromPoints(points.map(([x, y]) => new THREE.Vector3(x, y, 0))),
    new THREE.LineBasicMaterial({ color: tokenColor("--viewer-bed-edge") }),
  );
  group.add(outline);
  // A 10 mm grid inside the bed's bounding box (clipped visually by the fill colour only).
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const grid: number[] = [];
  for (let x = Math.ceil(minX / 10) * 10; x <= maxX; x += 10) grid.push(x, minY, 0, x, maxY, 0);
  for (let y = Math.ceil(minY / 10) * 10; y <= maxY; y += 10) grid.push(minX, y, 0, maxX, y, 0);
  const gridGeometry = new THREE.BufferGeometry();
  gridGeometry.setAttribute("position", new THREE.Float32BufferAttribute(grid, 3));
  const gridLines = new THREE.LineSegments(
    gridGeometry,
    new THREE.LineBasicMaterial({ color: tokenColor("--viewer-grid") }),
  );
  gridLines.position.z = -0.02;
  group.add(gridLines);
  return group;
}

export function createViewer(container: HTMLElement, label: string) {
  const canvas = document.createElement("canvas");
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", label);
  // Not focusable: a picture for pointer and touch; the layer slider is the keyboard control.
  container.replaceChildren(canvas);
  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: true,
    preserveDrawingBuffer: true,
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  const scene = new THREE.Scene();
  scene.background = tokenColor("--viewer-bg");
  scene.add(new THREE.HemisphereLight(0xffffff, 0x444444, 2.2));
  const sun = new THREE.DirectionalLight(0xffffff, 1.6);
  sun.position.set(-1, -2, 3);
  scene.add(sun);
  const camera = new THREE.PerspectiveCamera(40, 1, 0.5, 5000);
  camera.up.set(0, 0, 1); // printers are Z-up
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = false; // no inertia: nothing moves by itself (reduced motion, GPU)

  let frame = 0;
  const render = () => {
    frame = 0;
    renderer.render(scene, camera);
  };
  const requestRender = () => {
    if (!frame) frame = requestAnimationFrame(render);
  };
  controls.addEventListener("change", requestRender);

  let framed: Box | null = null;
  let touched = false;
  controls.addEventListener("start", () => {
    touched = true;
  });

  /** Frames a box (mm) from the front, a little above, like a person at the printer. */
  const place = (box: Box) => {
    const cx = (box.minX + box.maxX) / 2;
    const cy = (box.minY + box.maxY) / 2;
    const size = Math.max(box.maxX - box.minX, box.maxY - box.minY, (box.maxZ ?? 0) * 1.5, 20);
    // Distance that fits `size` in both fields of view (a phone held upright has a narrow
    // canvas), with a margin.
    const half = Math.tan((camera.fov * Math.PI) / 360);
    const distance = (size / 2 / half / Math.min(1, camera.aspect)) * 1.35;
    controls.target.set(cx, cy, (box.maxZ ?? 0) / 3);
    camera.position.set(cx, cy - distance * 0.8, (box.maxZ ?? 0) / 3 + distance * 0.6);
    camera.near = size / 200;
    camera.far = distance + size * 20;
    camera.updateProjectionMatrix();
    controls.update();
    requestRender();
  };

  const resize = () => {
    // A hidden screen has no size: keep the last one until it is shown again.
    if (!container.clientWidth || !container.clientHeight) return;
    renderer.setSize(container.clientWidth, container.clientHeight, false);
    camera.aspect = container.clientWidth / container.clientHeight;
    camera.updateProjectionMatrix();
    // Until the user moves the camera, keep the content framed for the new shape.
    if (framed && !touched) place(framed);
    requestRender();
  };
  const observer = new ResizeObserver(resize);
  observer.observe(container);
  resize();

  const frame3d = (box: Box) => {
    framed = box;
    place(box);
  };

  const dispose = () => {
    if (frame) cancelAnimationFrame(frame);
    observer.disconnect();
    controls.dispose();
    scene.traverse((obj) => {
      const drawable = obj as Partial<THREE.Mesh>;
      drawable.geometry?.dispose();
      const materials = Array.isArray(drawable.material) ? drawable.material : [drawable.material];
      for (const m of materials) m?.dispose();
    });
    renderer.dispose();
    // The browser keeps only a few WebGL contexts: give this one back at once.
    renderer.forceContextLoss();
    container.replaceChildren();
  };

  return { scene, requestRender, frame3d, dispose };
}
