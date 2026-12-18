import unittest
from pathlib import Path

from flask import Flask

import i18n
from helpers import auth_error_response
from supabase_auth import SupabaseAuthError


ROOT = Path(__file__).resolve().parents[1]
app = Flask(__name__, template_folder=str(ROOT / "templates"))
app.secret_key = "auth-helper-test-secret-key-at-least-32-bytes"
app.jinja_env.globals["csrf_token"] = lambda: "test-csrf-token"
app.jinja_env.globals["t"] = lambda key, **values: i18n.translate("en", key, **values)
app.jinja_env.globals["current_lang"] = "en"
app.jinja_env.globals["is_rtl"] = False
app.add_url_rule("/", endpoint="dashboard", view_func=lambda: "")
app.add_url_rule("/about", endpoint="about", view_func=lambda: "")
app.add_url_rule("/login", endpoint="login", view_func=lambda: "")
app.add_url_rule("/register", endpoint="register", view_func=lambda: "")
app.add_url_rule("/forgot-password", endpoint="forgot_password", view_func=lambda: "")
app.add_url_rule("/resend", endpoint="resend_confirmation", view_func=lambda: "")


class AuthErrorResponseTests(unittest.TestCase):
    def response(self, error, operation="login"):
        with app.test_request_context("/login"):
            return auth_error_response(error, operation)

    def test_unconfirmed_email_gets_confirmation_guidance(self):
        body, status = self.response(SupabaseAuthError("email_not_confirmed", 400))

        self.assertEqual(status, 200)
        self.assertIn(
            "Please confirm your email address using the link we sent, then log in.",
            body,
        )
        self.assertIn("<h1 class=\"page-title\">Log in</h1>", body)
        self.assertNotIn("Something went wrong", body)
        self.assertNotIn("403", body)

    def test_login_rejection_shows_inline_friendly_error(self):
        body, status = self.response(SupabaseAuthError("request_rejected", 400))

        self.assertEqual(status, 401)
        self.assertIn(i18n.translate("en", "auth.login_failure"), body)
        self.assertIn('<h1 class="page-title">Log in</h1>', body)
        self.assertNotIn("Something went wrong", body)

    def test_unconfigured_auth_returns_service_unavailable(self):
        body, status = self.response(SupabaseAuthError("not_configured"), "register")

        self.assertEqual(status, 503)
        self.assertIn(i18n.translate("en", "supabase.not_configured"), body)

    def test_account_delete_unavailable_returns_friendly_message(self):
        body, status = self.response(
            SupabaseAuthError("service_key_not_configured"),
            "delete_account",
        )

        self.assertEqual(status, 503)
        self.assertIn(i18n.translate("en", "supabase.delete_unavailable"), body)

    def test_password_reset_requires_a_configured_redirect_origin(self):
        body, status = self.response(
            SupabaseAuthError("reset_redirect_not_configured"),
            "password_reset",
        )

        self.assertEqual(status, 503)
        self.assertIn(i18n.translate("en", "supabase.reset_not_configured"), body)


if __name__ == "__main__":
    unittest.main()
