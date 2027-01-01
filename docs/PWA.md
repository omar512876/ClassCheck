# ClassCheck PWA (Phase 1) — install, verify, update

ClassCheck is an installable Progressive Web App: teachers can add it to
their phone home screen and open it full-screen, with no app store. This
is Phase 1 of the mobile plan (PWA now → Capacitor Android later → Play
Store). Detector models and OCR stay server-side; the phone only captures
and displays.

## What ships

| Piece | Where |
| --- | --- |
| Manifest | `GET /manifest.webmanifest` (`pwa.py`, `application/manifest+json`) |
| Service worker | `GET /sw.js` (source `static/sw.js`, root scope) |
| Offline page | `GET /offline` (`templates/offline.html`, EN/FR/AR) |
| Icons | `GET /icons/*.png`, rasterized from the exact `static/img/logo-mark.svg` and embedded in `pwa_icons.py` |
| Install banner | `templates/_pwa_install.html` + `static/js/pwa.js` + `static/css/pwa.css` |

## Caching rules (privacy first)

Cache Storage is not keyed by user, so the service worker is default-deny:

- **Cached:** only public static assets (CSS/JS/logo/icons) and the
  offline page. Static assets are network-first with cache fallback, so a
  deploy is picked up immediately.
- **Never cached:** authenticated pages, student data, `/api/`, reports,
  exports, snapshots, room payloads, and every non-GET request. Those are
  network-only, so a shared device can never show one teacher's data to
  the next person.
- **Navigations:** network-first; the page itself is never stored. With
  no connection, the precached offline page appears (EN/FR/AR by browser
  language).
- The 3D room bundle (`room.js`, `room.css`, `three.min.js`) is **not**
  precached; it stays a lazy, isolated route.

## Requirements

- **HTTPS is mandatory** for installation and service workers (localhost
  works for development). On Azure Container Apps, enable HTTPS/ingress on the
  Container App and bind the custom domain with a managed certificate (see
  `docs/AZURE-CD.md` and `DEPLOY.md`). No extra environment variables or
  secrets are needed.

## Verify after deploying

1. Open `https://<your-domain>/manifest.webmanifest` — JSON with
   `name`, `start_url`, `display: "standalone"` and 192/512 icons.
2. Open `https://<your-domain>/sw.js` — JavaScript, and in Chrome
   DevTools → Application → Service Workers it shows as activated with
   scope `/`. Application → Manifest shows no installability errors.
3. Open `https://<your-domain>/offline` — the offline page in your
   language (`?lang=fr`, `?lang=ar` also work).
4. **Android Chrome (e.g. Galaxy A15):** open the site, use it briefly,
   then ⋮ menu → **Install app** (or tap the in-app install banner).
   The ClassCheck apple icon appears on the home screen and opens
   full-screen without a browser bar.
5. **Offline check:** open the installed app, enable airplane mode,
   reopen it — you should see the offline page, never another page's
   data. Turn airplane mode off and tap **Try again**.
6. **iPhone Safari:** Share → **Add to Home Screen**. (iOS shows our
   hint banner automatically; there is no automatic prompt on iOS.)

## Updating

- **Changed a precached asset** (CSS/JS/logo/offline page)? Bump
  `VERSION` in `static/sw.js` (e.g. `classcheck-pwa-v2`) in the same
  commit. Old caches are deleted on activation. The new worker waits
  until old tabs close — deliberately, so nobody loses form input to a
  forced reload; network-first pages mean nothing goes stale meanwhile.
- **Changed the logo?** Never redraw it. Edit
  `static/img/logo-mark.svg`, then regenerate the icons:
  `pip install cairosvg Pillow` (dev-only) and
  `python scripts/generate_pwa_icons.py`, and bump the SW `VERSION`.
- **Kill switch:** if a worker ever misbehaves, deploy a no-op
  `static/sw.js` (an empty fetch handler that deletes all caches and
  unregisters). `/sw.js` is served `no-cache`, so it reaches installed
  apps on their next visit.

## Known limits / next phase

- No web push yet. Push needs VAPID keys (private key server-side only)
  and, on iOS, only works after Add to Home Screen (iOS 16.4+). It is
  planned with the Capacitor phase, where native push (FCM) also lands.
- No offline student data, by design (privacy rule above). Offline-first
  reports would need a per-teacher cache cleared on logout — a deliberate
  product decision, not a default.
- Capacitor prerequisites (Phase 2): hosted HTTPS site with real teacher
  testers, native camera/back-button/push, bundled assets, Play Console
  account and the 12-tester × 14-day closed test for personal accounts.
  Target audience stays teachers (adults), never children, in store
  forms; the existing privacy/terms pages become the store policy links.
