// Cache-Version: bei jeder Aenderung statischer Assets (style.css/app.js/
// sw-Verhalten) um +1 erhoehen, damit alle Clients beim Start neu laden
const CACHE = "schwimmplaner-v13";
const APP_SHELL = [
  "/static/style.css",
  "/static/app.js",
  "/offline",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(APP_SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// Modus-Meldung der Seiten: Nur die installierte PWA (standalone) darf cachen
// und aus dem Cache ausliefern. Im normalen Browser ist der SW komplett
// pass-through (Offline-Funktionen sind der PWA vorbehalten).
let standaloneMode = false;
self.addEventListener("message", (event) => {
  if (event.data === "sp-mode-standalone") standaloneMode = true;
  else if (event.data === "sp-mode-browser") standaloneMode = false;
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin) return;
  if (!standaloneMode) return; // Browser: nichts cachen, nichts aus dem Cache

  // Export-Downloads und Importseiten nicht cachen
  if (url.pathname.includes("/export.") || url.pathname.includes("/import")) return;

  // Trainingspläne und Kurse: network first, fallback cache, zuletzt offline-Seite
  if (
    url.pathname === "/offline" ||
    url.pathname === "/" ||
    url.pathname === "/courses" ||
    url.pathname.startsWith("/courses/") ||
    url.pathname.startsWith("/plans/")
  ) {
    event.respondWith(
      fetch(event.request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(event.request, copy));
          }
          return response;
        })
        .catch(() =>
          caches.match(event.request).then((cached) => cached || caches.match("/offline"))
        )
    );
    return;
  }

  // Statische Dateien: cache first
  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.match(event.request).then(
        (cached) =>
          cached ||
          fetch(event.request).then((response) => {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(event.request, copy));
            return response;
          })
      )
    );
  }
});
