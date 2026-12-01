// Shared three.js setup for the plate and G-code viewers (D29). Renders on demand (only when
// the camera or the content changes), so an idle viewer costs the phone's GPU nothing.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

export function webglAvailable() {
  try {
    const canvas = document.createElement("canvas");
    return Boolean(canvas.getContext("webgl2") || canvas.getContext("webgl"));
  } catch {
    return false;
  }
}

// A colour design token (CSS custom property) as a THREE.Color; colours live in styles.css.
export function tokenColor(name, fallback = "#808080") {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return new THREE.Color(value || fallback);
}

// Bed outline and a light fill, from the printer's bed_shape ("0x0,220x0,220x220,0x220").
export function parseBedShape(text) {
  const points = String(text ?? "")
    .split(",")
    .map((p) => p.trim().split("x").map(Number))
    .filter((p) => p.length === 2 && p.every(Number.isFinite));
  return points.length >= 3 ? points : null;
}

export function bedObject(points) {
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
  const [minX, maxX, minY, maxY] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const grid = [];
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
  group.userData.box = { minX, maxX, minY, maxY };
  return group;
}

export function createViewer(container, label) {
  const canvas = document.createElement("canvas");
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", label);
  // Not focusable: a picture for pointer and touch; the layer slider is the keyboard control.
  container.replaceChildren(canvas);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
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

  const resize = () => {
    const width = Math.max(1, container.clientWidth);
    const height = Math.max(1, container.clientHeight);
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    requestRender();
  };
  const observer = new ResizeObserver(resize);
  observer.observe(container);
  resize();

  // Frames a box (mm) from the front, a little above, like a person at the printer.
  const frame3d = (box) => {
    const cx = (box.minX + box.maxX) / 2;
    const cy = (box.minY + box.maxY) / 2;
    const size = Math.max(box.maxX - box.minX, box.maxY - box.minY, (box.maxZ ?? 0) * 1.5, 20);
    // Distance that fits `size` in both the vertical and the horizontal field of view (a phone
    // held upright has a narrow canvas), with a margin.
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

  const dispose = () => {
    observer.disconnect();
    controls.dispose();
    scene.traverse((obj) => {
      obj.geometry?.dispose();
      const materials = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const m of materials) m?.dispose();
    });
    renderer.dispose();
    container.replaceChildren();
  };

  return { THREE, scene, camera, controls, renderer, requestRender, frame3d, dispose, canvas };
}
