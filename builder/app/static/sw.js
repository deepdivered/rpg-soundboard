// Service worker: lets the app install to the home screen. The page itself always comes from the
// server when it can be reached (so updates show at once); the saved copy is only used offline.
// /api/ calls and sounds are never cached.
const CACHE = "soundboard-shell-v1";
const SHELL = ["/", "/static/app.js", "/static/style.css", "/static/icons/icon-192.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return;
  const shell = url.pathname === "/" || SHELL.includes(url.pathname) || url.pathname.startsWith("/static/icons/");
  if (!shell) return;
  e.respondWith(fetch(req).then((res) => {
    if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(url.pathname, copy)); }
    return res;
  }).catch(() => caches.match(url.pathname)));
});
