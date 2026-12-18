"""Phase 1 PWA: installable ClassCheck, with a privacy-first service worker.

Routes (all public, no login, no student data):
    GET /manifest.webmanifest   web app manifest (application/manifest+json)
    GET /sw.js                  service worker, root scope (static/sw.js)
    GET /offline                offline fallback page (EN/FR/AR via ?lang=)
    GET /icons/<filename>       PNG icons rasterized from the exact logo

Caching policy (enforced in static/sw.js, asserted in tests/test_pwa.py):
the service worker caches ONLY public static assets and the offline page.
Authenticated pages, student data, API responses, exports, snapshots, room
payloads and every non-GET request are network-only and never stored, so a
shared device can never serve one teacher's data to the next person.
"""
import base64
import json

from flask import Blueprint, Response, abort, current_app, render_template, send_from_directory

from pwa_icons import ICON_PNG_B64

bp = Blueprint("pwa", __name__)

BRAND_PAPER = "#FFF8E8"

MANIFEST = {
    # Stable identity: never change "id" once teachers have installed.
    "id": "/",
    "name": "ClassCheck",
    "short_name": "ClassCheck",
    "description": (
        "ClassCheck helps teachers organise classrooms and review student "
        "work. AI scores are probability estimates, not proof."
    ),
    # "/" is the dashboard; logged-out teachers are redirected to login.
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "theme_color": BRAND_PAPER,
    "background_color": BRAND_PAPER,
    # The app itself is EN/FR/AR (in-app language switcher, Arabic is RTL);
    # the manifest only describes the install shell.
    "lang": "en",
    "dir": "ltr",
    "categories": ["education", "productivity"],
    "prefer_related_applications": False,
    "icons": [
        {
            "src": "/icons/icon-192.png",
            "sizes": "192x192",
            "type": "image/png",
            "purpose": "any",
        },
        {
            "src": "/icons/icon-512.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "any",
        },
        {
            "src": "/icons/maskable-512.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "maskable",
        },
        {
            "src": "/static/img/logo-mark.svg",
            "sizes": "any",
            "type": "image/svg+xml",
            "purpose": "any",
        },
    ],
}


@bp.route("/manifest.webmanifest")
def manifest():
    response = Response(
        json.dumps(MANIFEST), mimetype="application/manifest+json"
    )
    # Browsers re-check the manifest for updates; never pin a stale copy.
    response.headers["Cache-Control"] = "no-cache"
    return response


@bp.route("/sw.js")
def service_worker():
    """Serve the worker from the root so its scope covers the whole app."""
    response = send_from_directory(
        current_app.static_folder, "sw.js", mimetype="text/javascript"
    )
    response.headers["Service-Worker-Allowed"] = "/"
    # The worker script itself must always be revalidated, or updates
    # (including a future kill switch) would never reach installed apps.
    response.headers["Cache-Control"] = "no-cache"
    return response


@bp.route("/offline")
def offline():
    """Offline fallback, precached by the service worker in EN/FR/AR."""
    response = Response(render_template("offline.html"), mimetype="text/html")
    response.headers["Cache-Control"] = "no-cache"
    return response


@bp.route("/icons/<filename>")
def icon(filename):
    encoded = ICON_PNG_B64.get(filename)
    if encoded is None:
        abort(404)
    response = Response(base64.b64decode(encoded), mimetype="image/png")
    # Icon artwork only changes with a logo change + service-worker version
    # bump (see docs/PWA.md), so a long cache is safe.
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response

