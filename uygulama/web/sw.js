// Service worker of the panel: keeps the app shell so Hirelign opens like an installed app. It never
// touches the API: a CV, a posting or an answer is never put in a cache. Its scope is /panel/ only.
const VERSION = "hirelign-panel-v1";
const SHELL = ["/panel/", "/panel/css/app.css", "/panel/js/app.js", "/panel/js/alerts.js", "/panel/js/api.js", "/panel/js/career.js", "/panel/js/consent.js", "/panel/js/cvedit.js", "/panel/js/detail.js", "/panel/js/editor.js", "/panel/js/flow.js", "/panel/js/i18n.js", "/panel/js/interview.js", "/panel/js/jobs.js", "/panel/js/menu.js", "/panel/js/onboarding.js", "/panel/js/panel.js", "/panel/js/paste.js", "/panel/js/router.js", "/panel/js/saved.js", "/panel/js/session.js", "/panel/js/skills.js", "/panel/js/tailor.js", "/panel/js/wizard.js", "/panel/manifest.webmanifest", "/panel/icons/mark.svg", "/panel/icons/icon-192.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(VERSION).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k.startsWith("hirelign-") && k !== VERSION).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/") || !url.pathname.startsWith("/panel/") || url.pathname.startsWith("/panel/downloads/")) return;
  // A page address can carry a password-reset token: a page is never stored under its own address.
  const page = event.request.mode === "navigate";
  event.respondWith(
    fetch(event.request)
      .then((response) => {
        if (response.ok && !page) { const copy = response.clone(); caches.open(VERSION).then((cache) => cache.put(event.request, copy)); }
        return response;
      })
      .catch(() => caches.match(page ? "/panel/" : event.request).then((hit) => hit || Response.error())),
  );
});
