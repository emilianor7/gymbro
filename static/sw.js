// Service worker de GymBro. Se sirve desde /sw.js (scope raíz); el server
// inyecta la versión y la lista de archivos a precachear (ver main.py),
// así cualquier cambio en JS/CSS genera un SW nuevo y se actualiza solo.
const VERSION = "__VERSION__";
const PRECACHE = __PRECACHE__;
const SHELL = `gymbro-shell-${VERSION}`;
const MEDIA = "gymbro-media-v1";   // GIFs, íconos y fuentes: casi nunca cambian

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(SHELL)
      .then((c) => c.addAll(["/", ...PRECACHE]))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((k) => k.startsWith("gymbro-shell-") && k !== SHELL).map((k) => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

// Red primero: siempre la última versión si hay señal, la cache si no.
async function networkFirst(request, cacheKey) {
  const cache = await caches.open(SHELL);
  try {
    const res = await fetch(request);
    if (res.ok) cache.put(cacheKey, res.clone());
    return res;
  } catch (e) {
    const hit = await cache.match(cacheKey, { ignoreSearch: true });
    if (hit) return hit;
    throw e;
  }
}

// Cache primero: para assets pesados e inmutables.
async function cacheFirst(request) {
  const cache = await caches.open(MEDIA);
  // ignoreSearch: el ?v= del HTML no debe duplicar íconos en la cache
  const hit = await cache.match(request, { ignoreSearch: new URL(request.url).origin === location.origin });
  if (hit) return hit;
  const res = await fetch(request);
  if (res.ok || res.type === "opaque") cache.put(request, res.clone());
  return res;
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);

  if (url.origin === location.origin) {
    if (req.mode === "navigate" && url.pathname === "/") {
      event.respondWith(networkFirst(req, "/"));
    } else if (url.pathname.startsWith("/static/exercise_media/") || url.pathname.startsWith("/static/icons/")) {
      event.respondWith(cacheFirst(req));
    } else if (url.pathname.startsWith("/static/")) {
      // sin query en la clave: el ?v= del HTML no debe duplicar entradas
      event.respondWith(networkFirst(req, url.pathname));
    }
    // endpoints de la API (/routines, /sessions, /stats...) van directo a la red
  } else if (url.hostname === "fonts.googleapis.com" || url.hostname === "fonts.gstatic.com") {
    event.respondWith(cacheFirst(req));
  }
});

// ============================================================
// WEB PUSH: aviso de fin de descanso
// ============================================================
self.addEventListener("push", (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch { /* payload no JSON */ }
  event.waitUntil((async () => {
    // Si la app está en pantalla ella misma vibra y avisa: no duplicar.
    const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    if (data.tag === "rest" && wins.some((c) => c.visibilityState === "visible")) return;
    await self.registration.showNotification(data.title || "GymBro", {
      body: data.body || "",
      tag: data.tag || "gymbro",
      renotify: true,
      icon: "/static/icons/icon-192.png",
      badge: "/static/icons/icon-192.png",
      vibrate: [200, 100, 200, 100, 200],
      data: { url: data.url || "/" },
    });
  })());
});

// Tocar la notificación trae la app al frente (o la abre).
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil((async () => {
    const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const win = wins.find((c) => new URL(c.url).origin === location.origin);
    if (win) return win.focus();
    return self.clients.openWindow(event.notification.data?.url || "/");
  })());
});
