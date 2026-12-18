import os
import re
import unittest
from unittest.mock import patch

from detectors.bert_classifier import DistilBertDetector
from detectors.perplexity import Perplexity

import i18n

with (
    patch.object(Perplexity, "__init__", lambda self: None),
    patch.object(DistilBertDetector, "__init__", lambda self: None),
    patch.dict(os.environ, {"SECRET_KEY": "i18n-test-secret-key-at-least-32-bytes"}, clear=False),
    patch.dict(os.environ, {"DETECTOR_SECRET_KEY": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="}, clear=False),
):
    import app as project_app


class TranslationCompletenessTests(unittest.TestCase):
    def test_every_english_key_exists_in_french_and_arabic(self):
        english = set(i18n.TRANSLATIONS["en"])
        for lang in ("fr", "ar"):
            self.assertEqual(set(i18n.TRANSLATIONS[lang]), english, lang)


class LanguageSelectionTests(unittest.TestCase):
    def setUp(self):
        self.client = project_app.app.test_client()

    def test_lang_param_renders_french_and_sets_cookie(self):
        response = self.client.get("/login?lang=fr")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('lang="fr"', html)
        self.assertIn('dir="ltr"', html)
        self.assertIn("Se connecter", html)
        cookies = response.headers.getlist("Set-Cookie")
        self.assertTrue(any(c.startswith("lang=fr") for c in cookies), cookies)

    def test_lang_param_renders_arabic_rtl(self):
        response = self.client.get("/login?lang=ar")
        html = response.get_data(as_text=True)
        self.assertIn('lang="ar"', html)
        self.assertIn('dir="rtl"', html)
        self.assertIn("تسجيل الدخول", html)

    def test_cookie_persists_language_choice(self):
        self.client.get("/login?lang=fr")
        html = self.client.get("/login").get_data(as_text=True)
        self.assertIn('lang="fr"', html)
        self.assertIn("Se connecter", html)

    def test_invalid_lang_falls_back_to_english(self):
        html = self.client.get("/login?lang=xx").get_data(as_text=True)
        self.assertIn('lang="en"', html)
        self.assertIn("Log in", html)

    def test_accept_language_header_selects_language(self):
        html = self.client.get(
            "/login", headers={"Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"}
        ).get_data(as_text=True)
        self.assertIn("Se connecter", html)

    def test_layout_no_longer_shows_a_language_switcher(self):
        html = self.client.get("/login?lang=fr").get_data(as_text=True)
        self.assertNotIn("lang-switch__link", html)

    def test_profile_page_offers_the_language_options(self):
        with project_app.app.test_request_context("/profile"):
            html = project_app.render_template(
                "profile.html", teacher={"name": "Teacher", "email": "teacher@example.com"}
            )
        self.assertIn('href="/profile?lang=en"', html)
        self.assertIn('href="/profile?lang=fr"', html)
        self.assertIn('href="/profile?lang=ar"', html)
        self.assertIn("عربي", html)


class PasswordPolicyTests(unittest.TestCase):
    def test_each_rule_is_enforced(self):
        validate = project_app.password_validation_error
        self.assertEqual(validate("Ab1!"), "password.too_short")
        self.assertEqual(validate("password1!"), "password.no_uppercase")
        self.assertEqual(validate("PASSWORD1!"), "password.no_lowercase")
        self.assertEqual(validate("Password!"), "password.no_digit")
        self.assertEqual(validate("Password1"), "password.no_symbol")
        self.assertIsNone(validate("Valid-password1!"))

    def register_post(self, password):
        client = project_app.app.test_client()
        register_html = client.get("/register").get_data(as_text=True)
        csrf_token = re.search(r'name="csrf_token" value="([^"]+)"', register_html).group(1)
        with (
            patch.dict(os.environ, {"SUPABASE_AUTH_REDIRECT_URL": "https://app.example.com/login"}),
            patch.object(project_app, "auth_request", return_value={"user": {}}) as auth_request,
        ):
            response = client.post("/register", data={
                "username": "Teacher",
                "email": "teacher@example.com",
                "password": password,
                "confirmation": password,
                "consent_terms": "yes",
                "consent_authority": "yes",
                "csrf_token": csrf_token,
            })
        return response, auth_request

    def test_register_rejects_each_weak_password_before_calling_supabase(self):
        cases = {
            "Ab1!": "at least 8 characters",
            "password1!": "uppercase",
            "PASSWORD1!": "lowercase",
            "Password!": "number",
            "Password1": "symbol",
        }
        for password, fragment in cases.items():
            with self.subTest(password=password):
                response, auth_request = self.register_post(password)
                self.assertEqual(response.status_code, 400)
                self.assertIn(fragment, response.get_data(as_text=True))
                auth_request.assert_not_called()

    def test_register_accepts_a_compliant_password(self):
        response, auth_request = self.register_post("Valid-password1!")
        self.assertEqual(response.status_code, 302)
        auth_request.assert_called_once()

    def test_password_reset_callback_rejects_weak_password(self):
        client = project_app.app.test_client()
        page = client.get("/password-reset?token_hash=one-time-token&type=recovery")
        csrf_token = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True)).group(1)
        with patch.object(project_app, "auth_request") as auth_request:
            response = client.post("/password-reset", data={
                "token_hash": "one-time-token",
                "password": "weakpassword",
                "confirmation": "weakpassword",
                "csrf_token": csrf_token,
            })
        self.assertEqual(response.status_code, 400)
        self.assertIn("uppercase", response.get_data(as_text=True))
        auth_request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
