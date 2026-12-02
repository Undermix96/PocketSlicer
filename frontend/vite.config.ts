import { defineConfig } from "vite";

// Relative URLs everywhere so a reverse proxy subpath works too (D45).
export default defineConfig({
  base: "./",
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
