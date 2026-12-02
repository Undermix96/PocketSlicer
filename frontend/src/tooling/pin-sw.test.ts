import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { ASSETS_MARKER, CACHE_MARKER, pinServiceWorker } from "./pin-sw.ts";

const worker = readFileSync(new URL("../../public/sw.js", import.meta.url), "utf8");

describe("pinServiceWorker", () => {
  it("the shipped worker has both markers once", () => {
    expect(worker.split(CACHE_MARKER)).toHaveLength(2);
    expect(worker.split(ASSETS_MARKER)).toHaveLength(2);
  });

  it("names the cache after the build and lists only hashed asset files", () => {
    const out = pinServiceWorker(worker, "abc123def456", [
      "assets/index-B9vFPJl4.css",
      "assets/index-D06vA4A9.js",
      "assets/index-D06vA4A9.js",
      "index.html",
      "assets/../sw.js",
    ]);
    expect(out).toContain('const CACHE = "pocketslicer-abc123def456";');
    expect(out).toContain(
      'const ASSETS = ["assets/index-B9vFPJl4.css","assets/index-D06vA4A9.js"];',
    );
    expect(out).not.toContain(CACHE_MARKER);
  });

  it("refuses a worker without markers or a bad id", () => {
    expect(() => pinServiceWorker("x", "abcdef12", [])).toThrow();
    expect(() => pinServiceWorker(worker, "not hex!", [])).toThrow();
  });
});
