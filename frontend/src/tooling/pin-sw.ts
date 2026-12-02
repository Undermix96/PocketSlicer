// Build step for the service worker (D55, backlog S15): names its cache after the build and
// lists the build's own hashed files, so an installed app caches only what this release shipped
// and drops the previous release's cache on update. Pure, so it is tested without a build.

export const CACHE_MARKER = 'const CACHE = "pocketslicer-dev";';
export const ASSETS_MARKER = "const ASSETS = [];";

/** The worker source with the build id and the asset list filled in; throws if a marker is gone. */
export function pinServiceWorker(source: string, buildId: string, assets: string[]): string {
  if (!/^[0-9a-f]{8,64}$/.test(buildId)) throw new Error("build id must be hex");
  for (const marker of [CACHE_MARKER, ASSETS_MARKER]) {
    if (source.split(marker).length !== 2) throw new Error(`sw.js must contain ${marker} once`);
  }
  const list = [...new Set(assets)].filter((a) => /^assets\/[\w.-]+$/.test(a)).sort();
  return source
    .replace(CACHE_MARKER, `const CACHE = "pocketslicer-${buildId}";`)
    .replace(ASSETS_MARKER, `const ASSETS = ${JSON.stringify(list)};`);
}
