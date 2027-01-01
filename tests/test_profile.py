import os
import re
import unittest
from unittest.mock import patch

import psycopg2

from detectors.bert_classifier import DistilBertDetector
from detectors.perplexity import Perplexity
from supabase_auth import SupabaseAuthError


with (
    patch.object(Perplexity, "__init__", lambda self: None),
    patch.object(DistilBertDetector, "__init__", lambda self: None),
    patch.dict(os.environ, {"SECRET_KEY": "profile-test-secret-key-at-least-32-bytes"}, clear=False),
):
    import app as project_app

project_app.app.config["APP_BASE_URL"] = "https://example.test"


class ProfileRouteTests(unittest.TestCase):
    teacher = {
        "name": "Test Teacher",
        "email": "teacher@example.com",
        "supabase_user_id": "de305d54-75b4-431b-adb2-eb6b9e546014",
    }

    def setUp(self):
        self.client = project_app.app.test_client()
        with self.client.session_transaction() as session:
            session["user_id"] = 17

    def csrf_token(self):
        with patch.object(project_app, "query", return_value=[self.teacher]):
            response = self.client.get("/profile")
        match = re.search(
            r'type="hidden" name="csrf_token" value="([^"]+)"',
            response.get_data(as_text=True),
        )
        return match.group(1)

    def test_profile_requires_login(self):
        response = project_app.app.test_client().get("/profile")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login")

    def test_account_actions_require_csrf_tokens(self):
        with (
            patch.object(project_app, "auth_request") as auth_request,
            patch.object(project_app, "delete_auth_user") as delete_auth_user,
        ):
            reset_response = self.client.post("/profile/password-reset")
            delete_response = self.client.post(
                "/profile/delete",
                data={"confirm_delete": "yes"},
            )

        self.assertEqual(reset_response.status_code, 400)
        self.assertEqual(delete_response.status_code, 400)
        auth_request.assert_not_called()
        delete_auth_user.assert_not_called()

    def test_password_reset_uses_signed_in_teachers_email(self):
        token = self.csrf_token()
        with (
            patch.object(project_app, "query", return_value=[self.teacher]),
            patch.object(project_app, "auth_request", return_value={}) as auth_request,
        ):
            response = self.client.post(
                "/profile/password-reset",
                data={"csrf_token": token, "confirm_password_reset": "yes"},
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/profile")
        auth_request.assert_called_once_with(
            "recover",
            {"email": "teacher@example.com"},
            redirect_to="https://example.test/password-reset",
        )

    def test_password_reset_email_requires_confirmation_checkbox(self):
        token = self.csrf_token()
        with (
            patch.object(project_app, "query", return_value=[self.teacher]),
            patch.object(project_app, "auth_request") as auth_request,
        ):
            response = self.client.post(
                "/profile/password-reset",
                data={"csrf_token": token},
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/profile")
        auth_request.assert_not_called()

    def test_sign_out_requires_confirmation_checkbox(self):
        token = self.csrf_token()
        response = self.client.post("/logout", data={"csrf_token": token})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/profile")
        with self.client.session_transaction() as session:
            self.assertEqual(session["user_id"], 17)

        response = self.client.post(
            "/logout",
            data={"csrf_token": token, "confirm_logout": "yes"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/")
        with self.client.session_transaction() as session:
            self.assertNotIn("user_id", session)

    def test_password_reset_callback_updates_password_with_verified_token(self):
        response = self.client.get(
            "/password-reset?token_hash=one-time-token&type=recovery"
        )
        html = response.get_data(as_text=True)
        token = re.search(
            r'type="hidden" name="csrf_token" value="([^"]+)"',
            html,
        ).group(1)

        with (
            patch.object(
                project_app,
                "auth_request",
                return_value={"access_token": "temporary-access-token"},
            ) as auth_request,
            patch.object(project_app, "update_auth_user", return_value={}) as update_user,
        ):
            response = self.client.post(
                "/password-reset",
                data={
                    "csrf_token": token,
                    "token_hash": "one-time-token",
                    "password": "New-strong-password1!",
                    "confirmation": "New-strong-password1!",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login?password_reset=complete")
        auth_request.assert_called_once_with(
            "verify",
            {"token_hash": "one-time-token", "type": "recovery"},
        )
        update_user.assert_called_once_with(
            "temporary-access-token",
            {"password": "New-strong-password1!"},
        )
        login_page = self.client.get(response.location).get_data(as_text=True)
        self.assertIn("Your password has been updated.", login_page)
        with self.client.session_transaction() as session:
            self.assertNotIn("user_id", session)

    def test_password_reset_callback_rejects_mismatched_passwords(self):
        response = self.client.get(
            "/password-reset?token_hash=one-time-token&type=recovery"
        )
        token = re.search(
            r'type="hidden" name="csrf_token" value="([^"]+)"',
            response.get_data(as_text=True),
        ).group(1)

        with patch.object(project_app, "auth_request") as auth_request:
            response = self.client.post(
                "/password-reset",
                data={
                    "csrf_token": token,
                    "token_hash": "one-time-token",
                    "password": "new-password",
                    "confirmation": "different-password",
                },
            )

        self.assertEqual(response.status_code, 400)
        auth_request.assert_not_called()

    def test_delete_requires_explicit_checkbox_confirmation(self):
        token = self.csrf_token()
        with (
            patch.object(project_app, "query") as query,
            patch.object(project_app, "delete_auth_user") as delete_auth_user,
            patch.object(project_app, "execute_many") as execute_many,
        ):
            response = self.client.post(
                "/profile/delete",
                data={"csrf_token": token},
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/profile")
        query.assert_not_called()
        delete_auth_user.assert_not_called()
        execute_many.assert_not_called()

    def test_delete_requires_typing_the_username_exactly(self):
        token = self.csrf_token()
        with (
            patch.object(project_app, "query", return_value=[self.teacher]),
            patch.object(project_app, "delete_auth_user") as delete_auth_user,
            patch.object(project_app, "execute_many") as execute_many,
        ):
            wrong = self.client.post(
                "/profile/delete",
                data={
                    "csrf_token": token,
                    "confirm_delete": "yes",
                    "confirm_username": "wrong name",
                },
            )
            missing = self.client.post(
                "/profile/delete",
                data={"csrf_token": token, "confirm_delete": "yes"},
            )

        for response in (wrong, missing):
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response.location, "/profile")
        delete_auth_user.assert_not_called()
        execute_many.assert_not_called()
        with self.client.session_transaction() as session:
            self.assertEqual(session["user_id"], 17)

    def test_delete_removes_local_account_data_then_supabase_user(self):
        token = self.csrf_token()
        operations = []

        def delete_user(user_id):
            operations.append(("auth", user_id))

        def delete_local_data(statements):
            operations.append(("database", statements))

        with (
            patch.object(project_app, "query", return_value=[self.teacher]),
            patch.object(project_app, "delete_auth_user", side_effect=delete_user),
            patch.object(project_app, "execute_many", side_effect=delete_local_data),
        ):
            response = self.client.post(
                "/profile/delete",
                data={
                    "csrf_token": token,
                    "confirm_delete": "yes",
                    "confirm_username": self.teacher["name"],
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login?account_deleted=complete")
        self.assertEqual(operations[0][0], "database")
        self.assertEqual(operations[0][1][0][0].strip().split()[2], "report_rollups")
        self.assertEqual(
            [statement[0].strip().split()[2] for statement in operations[0][1][1:]],
            ["students", "classrooms", "teachers"],
        )
        self.assertEqual(
            operations[1],
            ("auth", self.teacher["supabase_user_id"]),
        )
        with self.client.session_transaction() as session:
            self.assertNotIn("user_id", session)

    def test_local_cleanup_failure_keeps_auth_account_and_session(self):
        token = self.csrf_token()
        with (
            patch.object(project_app, "query", return_value=[self.teacher]),
            patch.object(project_app, "delete_auth_user") as delete_auth_user,
            patch.object(project_app, "execute_many", side_effect=psycopg2.Error("down")),
        ):
            response = self.client.post(
                "/profile/delete",
                data={
                    "csrf_token": token,
                    "confirm_delete": "yes",
                    "confirm_username": self.teacher["name"],
                },
            )

        self.assertEqual(response.status_code, 503)
        delete_auth_user.assert_not_called()
        with self.client.session_transaction() as session:
            self.assertEqual(session["user_id"], 17)

    def test_delete_cleans_local_data_if_supabase_user_is_already_gone(self):
        token = self.csrf_token()
        with (
            patch.object(project_app, "query", return_value=[self.teacher]),
            patch.object(
                project_app,
                "delete_auth_user",
                side_effect=SupabaseAuthError("user_not_found", 404),
            ),
            patch.object(project_app, "execute_many") as execute_many,
        ):
            response = self.client.post(
                "/profile/delete",
                data={
                    "csrf_token": token,
                    "confirm_delete": "yes",
                    "confirm_username": self.teacher["name"],
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login?account_deleted=complete")
        execute_many.assert_called_once()

    def test_supabase_delete_failure_after_local_cleanup_reports_and_clears_session(self):
        token = self.csrf_token()
        with (
            patch.object(project_app, "query", return_value=[self.teacher]),
            patch.object(
                project_app,
                "delete_auth_user",
                side_effect=SupabaseAuthError("connection_error"),
            ),
            patch.object(project_app, "execute_many") as execute_many,
        ):
            response = self.client.post(
                "/profile/delete",
                data={
                    "csrf_token": token,
                    "confirm_delete": "yes",
                    "confirm_username": self.teacher["name"],
                },
            )

        self.assertEqual(response.status_code, 503)
        execute_many.assert_called_once()
        with self.client.session_transaction() as session:
            self.assertNotIn("user_id", session)

    def test_profile_shows_appearance_options_with_current_default(self):
        with patch.object(project_app, "query", return_value=[self.teacher]):
            response = self.client.get("/profile")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        # Original look: no data attributes, and Default is the checked option.
        self.assertNotIn("data-palette=", html)
        self.assertNotIn("data-font=", html)
        self.assertIn('name="font" value="default" checked', html)
        self.assertIn('name="palette" value="default" checked', html)
        for value in ("serif", "sans", "readable"):
            self.assertIn(f'name="font" value="{value}"', html)
        for value in ("ocean", "forest", "grape"):
            self.assertIn(f'name="palette" value="{value}"', html)

    def test_appearance_requires_login_and_csrf(self):
        anonymous = project_app.app.test_client()
        login_page = anonymous.get("/login").get_data(as_text=True)
        token = re.search(
            r'type="hidden" name="csrf_token" value="([^"]+)"', login_page
        ).group(1)
        response = anonymous.post(
            "/profile/appearance",
            data={"csrf_token": token, "palette": "ocean", "font": "serif"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login")

        self.csrf_token()  # establish a session CSRF token first
        response = self.client.post(
            "/profile/appearance", data={"palette": "ocean", "font": "serif"}
        )
        self.assertEqual(response.status_code, 400)

    def test_appearance_saves_cookies_and_applies_on_profile(self):
        token = self.csrf_token()
        with patch.object(project_app, "query", return_value=[self.teacher]):
            response = self.client.post(
                "/profile/appearance",
                data={"csrf_token": token, "palette": "ocean", "font": "serif"},
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/profile")
        cookies = "; ".join(response.headers.getlist("Set-Cookie"))
        self.assertIn("classcheck_palette=ocean", cookies)
        self.assertIn("classcheck_font=serif", cookies)

        with patch.object(project_app, "query", return_value=[self.teacher]):
            response = self.client.get("/profile")
        html = response.get_data(as_text=True)
        self.assertIn('data-palette="ocean"', html)
        self.assertIn('data-font="serif"', html)
        self.assertIn('name="palette" value="ocean" checked', html)
        self.assertIn('name="font" value="serif" checked', html)
        self.assertIn("Appearance saved.", html)

    def test_appearance_invalid_values_fall_back_to_default(self):
        token = self.csrf_token()
        with patch.object(project_app, "query", return_value=[self.teacher]):
            response = self.client.post(
                "/profile/appearance",
                data={"csrf_token": token, "palette": "hacked", "font": "hacked"},
            )
        self.assertEqual(response.status_code, 302)
        cookies = "; ".join(response.headers.getlist("Set-Cookie"))
        self.assertIn("classcheck_palette=default", cookies)
        self.assertIn("classcheck_font=default", cookies)

        with patch.object(project_app, "query", return_value=[self.teacher]):
            response = self.client.get("/profile")
        html = response.get_data(as_text=True)
        self.assertNotIn("data-palette=", html)
        self.assertNotIn("data-font=", html)


if __name__ == "__main__":
    unittest.main()
