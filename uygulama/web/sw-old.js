// What /sw.js answers now. The app used to live at "/" with a worker of its own; a browser that still has
// that worker gets this one, which deletes the old cache and removes itself.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(
  caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k.startsWith("hirelign-shell-")).map((k) => caches.delete(k))))
    .then(() => self.registration.unregister())
));
