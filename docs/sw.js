const SHELL_CACHE = "mirpur-deal-radar-shell-v3";
const DATA_CACHE = "mirpur-deal-radar-data-v1";
const SHELL_ASSETS = [
  "./",
  "./index.html",
  "./js/basket.js",
  "./manifest.json",
  "./icon.svg"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE).then((cache) => cache.addAll(SHELL_ASSETS))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  const allowed = new Set([SHELL_CACHE, DATA_CACHE]);
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => !allowed.has(key))
          .map((key) => caches.delete(key))
      )
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") {
    return;
  }

  const url = new URL(request.url);

  // Do not intercept cross-origin requests (CDNs, product thumbnails)
  if (url.origin !== self.location.origin) {
    return;
  }

  // Network-first for deals.json so users get the freshest Friday scrape
  if (url.pathname.endsWith("/data/deals.json")) {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(DATA_CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() =>
          caches.open(DATA_CACHE).then((cache) => cache.match(request))
            .then((cached) => cached || caches.match(request))
        )
    );
    return;
  }

  // Cache-first for same-origin app shell assets
  event.respondWith(
    caches.match(request).then((cached) => {
      if (cached) {
        return cached;
      }
      return fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(SHELL_CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => {
          if (request.mode === "navigate") {
            return caches.match("./index.html");
          }
          return undefined;
        });
    })
  );
});
