// Service worker of the installed app (D45). Registered only in secure contexts (HTTPS).
// Do not break: the API is never cached, so a job is never shown with stale data.
//   - pages: network first, the cached page when offline;
//   - assets/ of this build (hashed file names): cache first; other assets/: network only;
//   - everything else: network, with the cached copy as a fallback.
// The build fills in CACHE and ASSETS (src/build/pin-sw.ts, D55): each release has its own cache,
// and the previous one is deleted when this worker activates.

const CACHE = "pocketslicer-dev";
const ASSETS = [];
const PINNED = new Set(ASSETS);
const MAX_ENTRIES = 60;

self.addEventListener("install", (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) => Promise.all(names.filter((n) => n !== CACHE).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  );
});

async function store(request, response) {
  if (!response.ok || response.type !== "basic") return;
  const cache = await caches.open(CACHE);
  await cache.put(request, response);
  const keys = await cache.keys();
  // Old releases' assets leave first (the cache keeps insertion order).
  await Promise.all(
    keys.slice(0, Math.max(0, keys.length - MAX_ENTRIES)).map((k) => cache.delete(k)),
  );
}

async function networkFirst(event, key, shell = false) {
  try {
    const response = await fetch(event.request);
    if (shell && !response.ok) {
      // A proxy error page while the server restarts: the app is shown instead.
      const cached = await caches.match(key);
      if (cached) return cached;
    }
    event.waitUntil(store(key, response.clone()));
    return response;
  } catch (error) {
    const cached = await caches.match(key);
    if (cached) return cached;
    throw error;
  }
}

async function cacheFirst(event) {
  const cached = await caches.match(event.request);
  if (cached) return cached;
  const response = await fetch(event.request);
  event.waitUntil(store(event.request, response.clone()));
  return response;
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  const scope = new URL(self.registration.scope);
  if (request.method !== "GET" || url.origin !== scope.origin) return;
  if (!url.pathname.startsWith(scope.pathname)) return;
  const path = url.pathname.slice(scope.pathname.length);
  if (path === "api" || path.startsWith("api/")) return;
  if (request.mode === "navigate") {
    // Only the app's own page is the offline shell; a visit to icon.svg or a licence file is not.
    if (path === "" || path === "index.html")
      event.respondWith(networkFirst(event, scope.href, true));
  } else if (path.startsWith("assets/")) {
    if (PINNED.has(path)) event.respondWith(cacheFirst(event));
  } else event.respondWith(networkFirst(event, request));
});
