import os
import re
import unittest
from unittest.mock import patch

import i18n
from detectors.bert_classifier import DistilBertDetector
from detectors.perplexity import Perplexity
from supabase_auth import SupabaseAuthError


with (
    patch.object(Perplexity, "__init__", lambda self: None),
    patch.object(DistilBertDetector, "__init__", lambda self: None),
    patch.dict(
        os.environ,
        {"SECRET_KEY": "auth-email-flow-test-secret-key-32-bytes"},
        clear=False,
    ),
):
    import app as project_app

project_app.app.config["APP_BASE_URL"] = "https://example.test"


def csrf_from(html):
    return re.search(
        r'type="hidden" name="csrf_token" value="([^"]+)"',
        html,
    ).group(1)


class ForgotPasswordTests(unittest.TestCase):
    def setUp(self):
        self.client = project_app.app.test_client()

    def csrf_token(self):
        html = self.client.get("/forgot-password").get_data(as_text=True)
        return csrf_from(html)

    def test_page_renders_form_with_csrf_and_login_link(self):
        response = self.client.get("/forgot-password")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('action="/forgot-password"', html)
        self.assertIn('name="email"', html)
        self.assertIn('name="csrf_token"', html)
        self.assertIn('href="/login"', html)
        self.assertIn(i18n.translate("en", "auth.forgot_heading"), html)

    def test_recover_alias_renders_the_same_form(self):
        response = self.client.get("/recover")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'action="/forgot-password"',
            response.get_data(as_text=True),
        )

    def test_post_requires_csrf_token(self):
        with patch.object(project_app, "auth_request") as auth_request:
            response = self.client.post(
                "/forgot-password",
                data={"email": "teacher@example.com"},
            )

        self.assertEqual(response.status_code, 400)
        auth_request.assert_not_called()

    def test_recover_sends_reset_link_to_configured_origin(self):
        token = self.csrf_token()
        with patch.object(
            project_app, "auth_request", return_value={}
        ) as auth_request:
            response = self.client.post(
                "/forgot-password",
                data={"csrf_token": token, "email": " Teacher@Example.com "},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            i18n.translate("en", "msg.forgot_email_sent"),
            response.get_data(as_text=True),
        )
        auth_request.assert_called_once_with(
            "recover",
            {"email": "teacher@example.com"},
            redirect_to="https://example.test/password-reset",
        )

    def test_unknown_account_gets_the_same_generic_response(self):
        token = self.csrf_token()
        with patch.object(
            project_app,
            "auth_request",
            side_effect=SupabaseAuthError("user_not_found", 400),
        ):
            unknown = self.client.post(
                "/forgot-password",
                data={"csrf_token": token, "email": "unknown@example.com"},
            )
        with patch.object(project_app, "auth_request", return_value={}):
            known = self.client.post(
                "/forgot-password",
                data={"csrf_token": token, "email": "known@example.com"},
            )

        self.assertEqual(unknown.status_code, 200)
        self.assertEqual(known.status_code, 200)
        self.assertEqual(unknown.get_data(), known.get_data())
        self.assertIn(
            i18n.translate("en", "msg.forgot_email_sent"),
            unknown.get_data(as_text=True),
        )
        self.assertNotIn("user_not_found", unknown.get_data(as_text=True))

    def test_invalid_email_is_rejected_before_calling_supabase(self):
        token = self.csrf_token()
        with patch.object(project_app, "auth_request") as auth_request:
            response = self.client.post(
                "/forgot-password",
                data={"csrf_token": token, "email": "not-an-email"},
            )

        self.assertEqual(response.status_code, 400)
        auth_request.assert_not_called()

    def test_missing_app_base_url_returns_service_unavailable(self):
        token = self.csrf_token()
        with (
            patch.dict(project_app.app.config, {"APP_BASE_URL": ""}),
            patch.object(project_app, "auth_request") as auth_request,
        ):
            response = self.client.post(
                "/forgot-password",
                data={"csrf_token": token, "email": "teacher@example.com"},
            )

        self.assertEqual(response.status_code, 503)
        self.assertIn(
            i18n.translate("en", "supabase.reset_not_configured"),
            response.get_data(as_text=True),
        )
        auth_request.assert_not_called()

    def test_rate_limits_are_still_surfaced(self):
        token = self.csrf_token()
        with patch.object(
            project_app,
            "auth_request",
            side_effect=SupabaseAuthError("over_email_send_rate_limit", 429),
        ):
            response = self.client.post(
                "/forgot-password",
                data={"csrf_token": token, "email": "teacher@example.com"},
            )

        self.assertEqual(response.status_code, 429)
        self.assertIn(i18n.translate("en", "supabase.rate_limited"), response.get_data(as_text=True))


class ResendConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.client = project_app.app.test_client()

    def csrf_token(self):
        html = self.client.get("/resend").get_data(as_text=True)
        return csrf_from(html)

    def test_page_renders_form_with_csrf_and_login_link(self):
        response = self.client.get("/resend")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('action="/resend"', html)
        self.assertIn('name="email"', html)
        self.assertIn('name="csrf_token"', html)
        self.assertIn('href="/login"', html)
        self.assertIn(i18n.translate("en", "auth.resend_heading"), html)

    def test_post_requires_csrf_token(self):
        with patch.object(project_app, "auth_request") as auth_request:
            response = self.client.post(
                "/resend",
                data={"email": "teacher@example.com"},
            )

        self.assertEqual(response.status_code, 400)
        auth_request.assert_not_called()

    def test_resend_requests_signup_confirmation_with_configured_redirect(self):
        token = self.csrf_token()
        redirect_url = "https://app.example.com/login"
        with (
            patch.dict(
                os.environ,
                {"SUPABASE_AUTH_REDIRECT_URL": redirect_url},
            ),
            patch.object(
                project_app, "auth_request", return_value={}
            ) as auth_request,
        ):
            response = self.client.post(
                "/resend",
                data={"csrf_token": token, "email": " Teacher@Example.com "},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            i18n.translate("en", "msg.resend_email_sent"),
            response.get_data(as_text=True),
        )
        auth_request.assert_called_once_with(
            "resend",
            {"type": "signup", "email": "teacher@example.com"},
            redirect_to=redirect_url,
        )

    def test_unknown_or_confirmed_account_gets_the_same_generic_response(self):
        token = self.csrf_token()
        with (
            patch.dict(
                os.environ,
                {"SUPABASE_AUTH_REDIRECT_URL": "https://app.example.com/login"},
            ),
            patch.object(
                project_app,
                "auth_request",
                side_effect=SupabaseAuthError("user_already_confirmed", 400),
            ),
        ):
            rejected = self.client.post(
                "/resend",
                data={"csrf_token": token, "email": "confirmed@example.com"},
            )
        with (
            patch.dict(
                os.environ,
                {"SUPABASE_AUTH_REDIRECT_URL": "https://app.example.com/login"},
            ),
            patch.object(project_app, "auth_request", return_value={}),
        ):
            accepted = self.client.post(
                "/resend",
                data={"csrf_token": token, "email": "pending@example.com"},
            )

        self.assertEqual(rejected.status_code, 200)
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(rejected.get_data(), accepted.get_data())
        self.assertIn(
            i18n.translate("en", "msg.resend_email_sent"),
            rejected.get_data(as_text=True),
        )

    def test_invalid_email_is_rejected_before_calling_supabase(self):
        token = self.csrf_token()
        with (
            patch.dict(
                os.environ,
                {"SUPABASE_AUTH_REDIRECT_URL": "https://app.example.com/login"},
            ),
            patch.object(project_app, "auth_request") as auth_request,
        ):
            response = self.client.post(
                "/resend",
                data={"csrf_token": token, "email": "not-an-email"},
            )

        self.assertEqual(response.status_code, 400)
        auth_request.assert_not_called()

    def test_missing_confirmation_redirect_returns_service_unavailable(self):
        token = self.csrf_token()
        with (
            patch.dict(os.environ, {"SUPABASE_AUTH_REDIRECT_URL": ""}),
            patch.object(project_app, "auth_request") as auth_request,
        ):
            response = self.client.post(
                "/resend",
                data={"csrf_token": token, "email": "teacher@example.com"},
            )

        self.assertEqual(response.status_code, 503)
        self.assertIn(
            i18n.translate("en", "supabase.redirect_not_configured"),
            response.get_data(as_text=True),
        )
        auth_request.assert_not_called()

    def test_resend_failure_returns_bad_gateway(self):
        token = self.csrf_token()
        with (
            patch.dict(
                os.environ,
                {"SUPABASE_AUTH_REDIRECT_URL": "https://app.example.com/login"},
            ),
            patch.object(
                project_app,
                "auth_request",
                side_effect=SupabaseAuthError("request_rejected", 500),
            ),
        ):
            response = self.client.post(
                "/resend",
                data={"csrf_token": token, "email": "teacher@example.com"},
            )

        self.assertEqual(response.status_code, 502)
        self.assertIn(
            i18n.translate("en", "supabase.resend_failed"),
            response.get_data(as_text=True),
        )


class LoginRecoveryLinksTests(unittest.TestCase):
    def test_login_page_links_to_forgot_password_but_not_resend(self):
        html = project_app.app.test_client().get("/login").get_data(as_text=True)

        self.assertIn('href="/forgot-password"', html)
        self.assertIn(i18n.translate("en", "auth.forgot_link"), html)
        self.assertNotIn('href="/resend"', html)
        self.assertNotIn("Resend confirmation email", html)


if __name__ == "__main__":
    unittest.main()
