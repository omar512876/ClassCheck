import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from detectors.bert_classifier import DistilBertDetector
from detectors.perplexity import Perplexity
from werkzeug.middleware.proxy_fix import ProxyFix

with (
    patch.object(Perplexity, "__init__", lambda self: None),
    patch.object(DistilBertDetector, "__init__", lambda self: None),
    patch.dict(os.environ, {"SECRET_KEY": "deploy-test-secret-key-at-least-32-bytes"}, clear=False),
    patch.dict(os.environ, {"DETECTOR_SECRET_KEY": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="}, clear=False),
):
    import app as project_app

ROOT = Path(__file__).resolve().parents[1]


class HealthCheckTests(unittest.TestCase):
    def setUp(self):
        project_app._db_healthz_ok_until = 0.0

    def test_healthz_returns_ok_without_login_or_database(self):
        client = project_app.app.test_client()
        with patch.object(project_app, "query") as query:
            response = client.get("/healthz")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(as_text=True), "ok")
        self.assertTrue(response.headers["Content-Type"].startswith("text/plain"))
        query.assert_not_called()

    def test_db_healthz_runs_one_query_without_login(self):
        client = project_app.app.test_client()
        with patch.object(project_app, "query") as query:
            response = client.get("/db-healthz")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(as_text=True), "ok")
        query.assert_called_once_with("SELECT 1")

    def test_db_healthz_reports_database_failure(self):
        client = project_app.app.test_client()
        with patch.object(project_app, "query", side_effect=RuntimeError("down")):
            response = client.get("/db-healthz")

        self.assertEqual(response.status_code, 503)

    def test_db_healthz_caches_success_so_floods_do_not_hit_the_database(self):
        client = project_app.app.test_client()
        with patch.object(project_app, "query", return_value=[]) as query:
            first = client.get("/db-healthz")
            second = client.get("/db-healthz")

        self.assertEqual((first.status_code, second.status_code), (200, 200))
        query.assert_called_once_with("SELECT 1")

    def test_missing_url_uses_the_existing_error_page(self):
        response = project_app.app.test_client().get("/no-such-page")

        self.assertEqual(response.status_code, 404)
        html = response.get_data(as_text=True)
        self.assertIn("error-card", html)
        self.assertIn("404", html)


class InputLimitTests(unittest.TestCase):
    def _client_with_session(self):
        client = project_app.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = 4
        return client

    def _csrf_token(self, client):
        with patch.object(project_app, "query", return_value=[]):
            page = client.get("/analyze").get_data(as_text=True)
        return re.search(r'type="hidden" name="csrf_token" value="([^"]+)"', page).group(1)

    def test_quick_check_rejects_more_than_30000_characters_before_running_detectors(self):
        client = self._client_with_session()
        token = self._csrf_token(client)

        with (
            patch.object(project_app, "query", return_value=[]),
            patch.object(project_app.scoring, "run_detectors") as run_detectors,
        ):
            response = client.post(
                "/analyze",
                data={"input_text": "x" * 30001, "csrf_token": token},
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("30000", response.get_data(as_text=True))
        run_detectors.assert_not_called()

    def test_quick_check_accepts_the_30000_character_limit(self):
        self.assertEqual(project_app.MAX_CHARS, 30000)
        client = self._client_with_session()
        with patch.object(project_app, "query", return_value=[]):
            page = client.get("/analyze").get_data(as_text=True)
        self.assertIn('maxlength="30000"', page)

    def test_text_requests_over_one_megabyte_are_rejected(self):
        response = project_app.app.test_client().post(
            "/login", data={"email": "a" * (1024 * 1024)}
        )

        self.assertEqual(response.status_code, 413)
        self.assertIn("too large", response.get_data(as_text=True))


class SessionAndProxyTests(unittest.TestCase):
    def test_proxy_fix_and_debug_are_configured(self):
        self.assertIsInstance(project_app.app.wsgi_app, ProxyFix)
        self.assertFalse(project_app.app.config["DEBUG"])
        self.assertTrue(project_app.app.config["SESSION_COOKIE_HTTPONLY"])
        self.assertEqual(project_app.app.config["SESSION_COOKIE_SAMESITE"], "Lax")

    def test_cookie_flags_are_set_on_the_session_cookie(self):
        client = project_app.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = 4
        cookie = client.get("/login").headers.get("Set-Cookie", "")

        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)

    def test_cookie_secure_turns_on_the_secure_flag(self):
        client = project_app.app.test_client()
        original = project_app.app.config["SESSION_COOKIE_SECURE"]
        try:
            project_app.app.config["SESSION_COOKIE_SECURE"] = True
            with client.session_transaction() as session:
                session["user_id"] = 4
            cookie = client.get("/login").headers.get("Set-Cookie", "")
        finally:
            project_app.app.config["SESSION_COOKIE_SECURE"] = original

        self.assertIn("Secure", cookie)

    def test_env_flag_parses_cookie_secure(self):
        with patch.dict(os.environ, {"COOKIE_SECURE": "1"}):
            self.assertTrue(project_app.env_flag("COOKIE_SECURE"))
        with patch.dict(os.environ, {"COOKIE_SECURE": "0"}):
            self.assertFalse(project_app.env_flag("COOKIE_SECURE"))

    def test_signed_in_pages_are_not_stored_by_shared_browser_caches(self):
        client = project_app.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = 4
        with patch.object(project_app, "query", return_value=[]):
            response = client.get("/analyze")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")


class ProductionEnvTests(unittest.TestCase):
    def test_production_requires_the_essential_variables(self):
        complete = {
            "APP_ENV": "production",
            "SECRET_KEY": "x" * 32,
            "DATABASE_URL": "postgresql://user:pass@host/db",
            "SUPABASE_URL": "https://example.supabase.co",
            "SUPABASE_ANON_KEY": "anon-key",
        }
        with patch.dict(os.environ, complete, clear=False):
            project_app.validate_production_env()

        with patch.dict(os.environ, {**complete, "DATABASE_URL": ""}, clear=False):
            with self.assertRaises(RuntimeError) as caught:
                project_app.validate_production_env()
        self.assertIn("DATABASE_URL", str(caught.exception))

    def test_non_production_does_not_require_secrets_at_startup(self):
        with patch.dict(
            os.environ,
            {"APP_ENV": "development", "DATABASE_URL": "", "SUPABASE_URL": ""},
            clear=False,
        ):
            project_app.validate_production_env()


class ContainerAssetTests(unittest.TestCase):
    def test_image_and_workflow_keep_the_production_defaults(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn('"--workers", "1"', dockerfile)
        self.assertIn("HF_HUB_OFFLINE=1", dockerfile)
        self.assertIn("tesseract-ocr", dockerfile)

        dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
        self.assertIn(".env", dockerignore.splitlines())

        workflow = (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
        self.assertIn("ghcr.io", workflow)
        self.assertIn("type=gha", workflow)
        self.assertIn("packages: write", workflow)

    def test_workflows_pin_actions_and_deploy_with_azure_cli(self):
        import re

        for name in ("build.yml", "azure-deploy.yml"):
            text = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
            uses = re.findall(r"uses:\s*([^\s#]+)", text)
            self.assertTrue(uses, name)
            for action in uses:
                self.assertRegex(action, r"^[^@]+@[0-9a-f]{40}$", f"{name}: {action}")

        deploy = (ROOT / ".github" / "workflows" / "azure-deploy.yml").read_text(encoding="utf-8")
        self.assertIn("az containerapp update", deploy)
        self.assertNotIn("container-apps-deploy-action", deploy)


if __name__ == "__main__":
    unittest.main()
