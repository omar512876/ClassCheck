/* ClassCheck service worker — Phase 1 PWA.
 *
 * Privacy rule (non-negotiable): this worker caches ONLY public static
 * assets and the offline page. Cache Storage is not keyed by user, so a
 * cached authenticated page could be served to the next person on a shared
 * device. Therefore, by default-deny design:
 *   - non-GET requests are never intercepted;
 *   - authenticated/student-data pages, API, exports, snapshots and room
 *     payloads are network-only (NEVER_CACHE_PATHS, and anything not on the
 *     static allowlist is left untouched);
 *   - navigations are network-first and their responses are NEVER cached —
 *     on network failure the precached offline page is shown instead;
 *   - allowlisted static assets are network-first with cache fallback, so
 *     a deploy is picked up immediately and offline still works.
 *
 * Updates: bump VERSION whenever a precached asset changes (see
 * docs/PWA.md). The new worker waits until old tabs close (no forced
 * reload that could lose a teacher's form input); because pages and
 * assets are network-first, waiting never serves stale content.
 * A page may post {type: "SKIP_WAITING"} to activate immediately.
 */
"use strict";

const VERSION = "classcheck-pwa-v1";
const STATIC_CACHE = VERSION + "-static";

/* Public shell only. Deliberately NOT precached: the 3D room
 * (js/room.js, css/room.css, vendor/three.min.js — lazy, isolated route,
 * ~750 KB) and page-specific js/reports.js. */
const PRECACHE_URLS = [
  "/offline?lang=en",
  "/offline?lang=fr",
  "/offline?lang=ar",
  "/manifest.webmanifest",
  "/static/styles.css",
  "/static/css/pwa.css",
  "/static/js/forms.js",
  "/static/js/motion.js",
  "/static/js/pwa.js",
  "/static/img/logo-mark.svg",
  "/static/img/favicon.svg",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/maskable-512.png",
  "/icons/apple-touch-icon.png",
];

/* Paths that must always go to the network and never be stored. The
 * allowlist below already excludes them; this list is the explicit,
 * auditable statement of the rule (asserted in tests/test_pwa.py). */
const NEVER_CACHE_PATHS = [
  "/api/",
  "/assignments",
  "/classrooms",
  "/reports",
  "/room",
  "/analyze",
  "/profile",
  "/settings",
  "/login",
  "/register",
  "/logout",
  "/welcome",
  "/recover",
  "/forgot-password",
  "/resend",
  "/password-reset",
  "/healthz",
];

/* Static assets that may be cached: public code/artwork only, minus the
 * lazy 3D-room bundle. */
const CACHEABLE_STATIC_PREFIXES = ["/static/", "/icons/"];
const NEVER_CACHE_STATIC = [
  "/static/js/room.js",
  "/static/css/room.css",
  "/static/vendor/",
];

function isNeverCachePath(pathname) {
  return NEVER_CACHE_PATHS.some(
    (prefix) => pathname === prefix || pathname.startsWith(prefix + "/") || pathname.startsWith(prefix)
  );
}

function isCacheableStatic(url) {
  if (isNeverCachePath(url.pathname)) return false;
  if (NEVER_CACHE_STATIC.some((prefix) => url.pathname.startsWith(prefix))) return false;
  return CACHEABLE_STATIC_PREFIXES.some((prefix) => url.pathname.startsWith(prefix));
}

function isCacheableResponse(response) {
  if (!response || !response.ok || response.type !== "basic") return false;
  const cacheControl = (response.headers.get("Cache-Control") || "").toLowerCase();
  /* Cache Storage ignores HTTP caching rules, so enforce them here. */
  return !cacheControl.includes("no-store") && !cacheControl.includes("private");
}

function offlineUrlFor(request) {
  const acceptLanguage = (request.headers.get("Accept-Language") || "").toLowerCase();
  if (acceptLanguage.startsWith("ar")) return "/offline?lang=ar";
  if (acceptLanguage.startsWith("fr")) return "/offline?lang=fr";
  return "/offline?lang=en";
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(STATIC_CACHE).then((cache) => cache.addAll(PRECACHE_URLS))
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) =>
        Promise.all(
          names
            .filter((name) => name !== STATIC_CACHE)
            .map((name) => caches.delete(name))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
});

self.addEventListener("fetch", (event) => {
  const request = event.request;

  /* Writes (login, uploads, scoring, deletion...) are never intercepted. */
  if (request.method !== "GET") return;

  const url = new URL(request.url);

  /* Cross-origin (e.g. Google Fonts) is left to the browser. */
  if (url.origin !== self.location.origin) return;

  /* Authenticated pages, student data, API, exports, snapshots, room
   * payloads: network-only, never stored. */
  if (isNeverCachePath(url.pathname)) return;

  if (request.mode === "navigate") {
    /* Network-first; the page response itself is never cached. Offline,
     * show the precached offline page in the browser's language. */
    event.respondWith(
      fetch(request).catch(() =>
        caches
          .match(offlineUrlFor(request), { ignoreSearch: false })
          .then((cached) => cached || caches.match("/offline?lang=en"))
      )
    );
    return;
  }

  if (isCacheableStatic(url)) {
    /* Network-first so deploys land immediately; cache is the offline
     * fallback only. */
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (isCacheableResponse(response)) {
            const copy = response.clone();
            caches.open(STATIC_CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => caches.match(request))
    );
  }
  /* Everything else: untouched, straight to the network. */
});
