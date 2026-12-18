"""Phase 1 PWA: manifest, icons, service-worker privacy rules, offline page.

The service worker is the security-critical piece: Cache Storage is not
keyed by user, so it must never store authenticated pages or student data.
These tests pin that contract down in the shipped static/sw.js.
"""
import json
import os
import struct
import unittest
from pathlib import Path
from unittest.mock import patch

from detectors.bert_classifier import DistilBertDetector
from detectors.perplexity import Perplexity

with (
    patch.object(Perplexity, "__init__", lambda self: None),
    patch.object(DistilBertDetector, "__init__", lambda self: None),
    patch.dict(os.environ, {"SECRET_KEY": "pwa-test-secret-key-at-least-32-bytes"}, clear=False),
    patch.dict(os.environ, {"DETECTOR_SECRET_KEY": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="}, clear=False),
):
    import app as project_app

ROOT = Path(__file__).resolve().parents[1]
SW_JS = (ROOT / "static" / "sw.js").read_text(encoding="utf-8")
PWA_JS = (ROOT / "static" / "js" / "pwa.js").read_text(encoding="utf-8")
LAYOUT = (ROOT / "templates" / "layout.html").read_text(encoding="utf-8")


def png_size(data):
    """(width, height) from a PNG IHDR chunk, no Pillow needed."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    return struct.unpack(">II", data[16:24])


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.client = project_app.app.test_client()

    def test_manifest_is_valid_and_installable(self):
        response = self.client.get("/manifest.webmanifest")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            response.headers["Content-Type"].startswith("application/manifest+json")
        )
        manifest = json.loads(response.get_data(as_text=True))
        self.assertEqual(manifest["name"], "ClassCheck")
        self.assertEqual(manifest["short_name"], "ClassCheck")
        self.assertTrue(manifest["description"])
        self.assertEqual(manifest["start_url"], "/")
        self.assertEqual(manifest["scope"], "/")
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["theme_color"], "#FFF8E8")
        self.assertEqual(manifest["background_color"], "#FFF8E8")
        self.assertEqual(manifest["lang"], "en")
        self.assertEqual(manifest["dir"], "ltr")
        self.assertFalse(manifest["prefer_related_applications"])

    def test_manifest_icons_exist_at_declared_sizes(self):
        manifest = json.loads(
            self.client.get("/manifest.webmanifest").get_data(as_text=True)
        )
        by_purpose = {}
        for icon in manifest["icons"]:
            by_purpose.setdefault(icon["purpose"], []).append(icon)
            if icon["type"] != "image/png":
                continue
            response = self.client.get(icon["src"])
            self.assertEqual(response.status_code, 200, icon["src"])
            self.assertTrue(
                response.headers["Content-Type"].startswith("image/png")
            )
            declared = tuple(int(n) for n in icon["sizes"].split("x"))
            self.assertEqual(png_size(response.get_data()), declared, icon["src"])
        any_sizes = {icon["sizes"] for icon in by_purpose["any"]}
        self.assertIn("192x192", any_sizes)
        self.assertIn("512x512", any_sizes)
        self.assertEqual(
            [icon["sizes"] for icon in by_purpose["maskable"]], ["512x512"]
        )

    def test_apple_touch_icon_is_180_png(self):
        response = self.client.get("/icons/apple-touch-icon.png")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(png_size(response.get_data()), (180, 180))

    def test_unknown_icon_is_404(self):
        self.assertEqual(self.client.get("/icons/nope.png").status_code, 404)


class ServiceWorkerTests(unittest.TestCase):
    def setUp(self):
        self.client = project_app.app.test_client()

    def test_service_worker_served_at_root_scope_uncached(self):
        response = self.client.get("/sw.js")
        self.assertEqual(response.status_code, 200)
        self.assertIn("javascript", response.headers["Content-Type"])
        self.assertEqual(response.headers["Service-Worker-Allowed"], "/")
        self.assertIn("no-cache", response.headers["Cache-Control"])
        self.assertEqual(response.get_data(as_text=True), SW_JS)

    def test_cache_is_versioned_and_old_caches_deleted(self):
        self.assertIn('const VERSION = "classcheck-pwa-v', SW_JS)
        self.assertIn("caches.delete", SW_JS)
        self.assertIn("clients.claim", SW_JS)
        self.assertIn("SKIP_WAITING", SW_JS)

    def test_private_routes_are_never_cached(self):
        for prefix in (
            "/api/", "/assignments", "/classrooms", "/reports", "/room",
            "/analyze", "/profile", "/settings", "/login", "/register",
            "/logout", "/password-reset",
        ):
            self.assertIn(f'"{prefix}"', SW_JS)
        # Non-GET and cross-origin requests are never intercepted, and
        # no-store/private responses are refused by the cache predicate.
        self.assertIn('request.method !== "GET"', SW_JS)
        self.assertIn("no-store", SW_JS)
        self.assertIn('"private"', SW_JS)
        # Navigations fall back to the offline page; they are not stored.
        self.assertIn('request.mode === "navigate"', SW_JS)
        self.assertIn("/offline?lang=", SW_JS)

    def test_room_bundle_is_not_precached(self):
        precache_block = SW_JS.split("PRECACHE_URLS = [")[1].split("]")[0]
        for asset in ("room.js", "room.css", "three.min.js", "reports.js"):
            self.assertNotIn(asset, precache_block)
        # ...and the lazy room assets are excluded from runtime caching too.
        for asset in ("/static/js/room.js", "/static/css/room.css", "/static/vendor/"):
            self.assertIn(asset, SW_JS)

    def test_precache_is_public_shell_only(self):
        precache_block = SW_JS.split("PRECACHE_URLS = [")[1].split("]")[0]
        for url in (
            "/offline?lang=en", "/offline?lang=fr", "/offline?lang=ar",
            "/static/styles.css", "/static/css/pwa.css",
            "/static/js/pwa.js", "/icons/icon-192.png",
            "/icons/maskable-512.png",
        ):
            self.assertIn(url, precache_block)


class LayoutAndOfflineTests(unittest.TestCase):
    def setUp(self):
        self.client = project_app.app.test_client()

    def test_layout_links_manifest_and_apple_icon(self):
        self.assertIn('rel="manifest" href="/manifest.webmanifest"', LAYOUT)
        self.assertIn('rel="apple-touch-icon" href="/icons/apple-touch-icon.png"', LAYOUT)
        self.assertIn('name="apple-mobile-web-app-capable"', LAYOUT)
        self.assertIn('name="theme-color" content="#FFF8E8"', LAYOUT)
        self.assertIn("viewport-fit=cover", LAYOUT)
        self.assertIn("js/pwa.js", LAYOUT)
        self.assertIn("_pwa_install.html", LAYOUT)

    def test_login_page_renders_install_banner_markup(self):
        response = self.client.get("/login")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('rel="manifest"', html)
        self.assertIn('id="pwa-install"', html)
        self.assertIn("Install ClassCheck", html)

    def test_offline_page_in_three_languages(self):
        expectations = {
            "en": "You are offline",
            "fr": "Vous êtes hors ligne",
            "ar": "أنت غير متصل بالإنترنت",
        }
        for lang, title in expectations.items():
            response = self.client.get(f"/offline?lang={lang}")
            self.assertEqual(response.status_code, 200)
            html = response.get_data(as_text=True)
            self.assertIn(title, html)
            self.assertIn("logo-mark.svg", html)
            self.assertIn("window.location.reload()", html)
        arabic = self.client.get("/offline?lang=ar").get_data(as_text=True)
        self.assertIn('dir="rtl"', arabic)

    def test_install_prompt_logic(self):
        self.assertIn("beforeinstallprompt", PWA_JS)
        self.assertIn("appinstalled", PWA_JS)
        self.assertIn("classcheck-pwa-install-dismissed", PWA_JS)
        self.assertIn("DISMISS_DAYS = 30", PWA_JS)
        self.assertIn("display-mode: standalone", PWA_JS)
        self.assertIn("navigator.standalone", PWA_JS)
        # Registration is feature-checked and cannot break the site.
        self.assertIn('"serviceWorker" in navigator', PWA_JS)
        self.assertIn('register("/sw.js"', PWA_JS)

    def test_homework_photo_upload_keeps_camera_input(self):
        capture = (ROOT / "templates" / "capture.html").read_text(encoding="utf-8")
        self.assertIn('accept="image/*" capture="environment"', capture)


if __name__ == "__main__":
    unittest.main()
