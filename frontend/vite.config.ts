import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { defineConfig, type Plugin } from "vite";
import { pinServiceWorker } from "./src/tooling/pin-sw.ts";

/** Fills the service worker's cache name and asset list after the build (D55, S15). */
function pinServiceWorkerPlugin(): Plugin {
  let assets: string[] = [];
  let outDir = "dist";
  return {
    name: "pocketslicer-pin-sw",
    apply: "build",
    configResolved(config) {
      outDir = config.build.outDir;
    },
    generateBundle(_, bundle) {
      assets = Object.keys(bundle).filter((name) => name.startsWith("assets/"));
    },
    closeBundle() {
      // public/ is copied by then; the id depends only on the hashed names of this build.
      const id = createHash("sha256").update(assets.sort().join("\n")).digest("hex").slice(0, 16);
      const file = join(outDir, "sw.js");
      writeFileSync(file, pinServiceWorker(readFileSync(file, "utf8"), id, assets));
    },
  };
}

// Relative URLs everywhere so a reverse proxy subpath works too (D45).
export default defineConfig({
  base: "./",
  plugins: [pinServiceWorkerPlugin()],
  oxc: { jsx: { runtime: "automatic", importSource: "preact" } },
  // three.js is one lazy chunk, loaded only when a viewer is shown.
  build: {
    outDir: "dist",
    emptyOutDir: true,
    assetsInlineLimit: 0,
    chunkSizeWarningLimit: 700,
    // The licences of the bundled packages ship with the build.
    license: { fileName: "third-party-licenses.md" },
  },
  worker: { format: "es" },
  server: { proxy: { "/api": "http://127.0.0.1:8080" } },
});
