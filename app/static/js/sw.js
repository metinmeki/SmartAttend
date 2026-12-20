// Service worker: makes the site installable and shows a friendly page when offline.
// Only the design files are stored on the phone. Pages and class photos contain personal
// data, so they are never cached.
var CACHE = "smartattend-v1";
var FILES = ["/static/offline.html", "/static/css/style.css", "/static/js/app.js", "/static/icons/icon-192.png"];

self.addEventListener("install", function (e) {
  e.waitUntil(caches.open(CACHE).then(function (c) { return c.addAll(FILES); }).then(function () { return self.skipWaiting(); }));
});

self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

self.addEventListener("fetch", function (e) {
  var req = e.request;
  if (req.method !== "GET") return; // uploads go straight to the server
  if (req.mode === "navigate") {
    e.respondWith(fetch(req).catch(function () { return caches.match("/static/offline.html"); }));
  } else if (FILES.indexOf(new URL(req.url).pathname) !== -1) {
    e.respondWith(fetch(req).catch(function () { return caches.match(req, { ignoreSearch: true }); }));
  }
});
