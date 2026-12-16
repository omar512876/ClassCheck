import os
import re
import unittest
from unittest.mock import patch

import psycopg2

import i18n
from detectors.bert_classifier import DistilBertDetector
from detectors.perplexity import Perplexity


with (
    patch.object(Perplexity, "__init__", lambda self: None),
    patch.object(DistilBertDetector, "__init__", lambda self: None),
    patch.dict(
        os.environ,
        {"SECRET_KEY": "onboarding-test-secret-key-at-least-32-bytes"},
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


class WelcomeRouteTests(unittest.TestCase):
    teacher = {
        "name": "Test Teacher",
        "email": "teacher@example.com",
        "supabase_user_id": "de305d54-75b4-431b-adb2-eb6b9e546014",
        "appearance_onboarded": False,
    }

    def setUp(self):
        self.client = project_app.app.test_client()
        with self.client.session_transaction() as session:
            session["user_id"] = 17

    def csrf_token(self):
        with patch.object(project_app, "query", return_value=[self.teacher]):
            response = self.client.get("/welcome")
        return csrf_from(response.get_data(as_text=True))

    def test_welcome_requires_login(self):
        response = project_app.app.test_client().get("/welcome")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login")

    def test_welcome_asks_for_favorite_color_and_font(self):
        with patch.object(project_app, "query", return_value=[self.teacher]):
            response = self.client.get("/welcome")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('action="/welcome"', html)
        self.assertIn('name="csrf_token"', html)
        self.assertIn("favorite color", html)
        self.assertIn(i18n.translate("en", "onboarding.color_question"), html)
        self.assertIn(i18n.translate("en", "onboarding.font_question"), html)
        for palette in ("default", "ocean", "forest", "grape"):
            self.assertIn(f'name="palette" value="{palette}"', html)
        for font in ("default", "serif", "sans", "readable"):
            self.assertIn(f'name="font" value="{font}"', html)
        self.assertIn('name="palette" value="default" checked', html)
        self.assertIn('name="font" value="default" checked', html)

    def test_already_onboarded_teacher_skips_welcome(self):
        teacher = {**self.teacher, "appearance_onboarded": True}
        with self.client.session_transaction() as session:
            session["needs_appearance_onboarding"] = True

        with patch.object(project_app, "query", return_value=[teacher]):
            response = self.client.get("/welcome")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/")
        with self.client.session_transaction() as session:
            self.assertNotIn("needs_appearance_onboarding", session)

    def test_new_teacher_is_kept_on_welcome_until_done(self):
        with self.client.session_transaction() as session:
            session["needs_appearance_onboarding"] = True

        with patch.object(project_app, "query", return_value=[self.teacher]):
            dashboard = self.client.get("/")
            welcome = self.client.get("/welcome")

        self.assertEqual(dashboard.status_code, 302)
        self.assertEqual(dashboard.location, "/welcome")
        self.assertEqual(welcome.status_code, 200)

    def test_post_saves_appearance_cookies_and_marks_account_onboarded(self):
        token = self.csrf_token()
        with self.client.session_transaction() as session:
            session["needs_appearance_onboarding"] = True
        updates = []

        def fake_query(sql, params=None, fetch=True):
            if "SELECT name, email" in sql:
                return [self.teacher]
            if "UPDATE teachers SET appearance_onboarded" in sql:
                updates.append((sql, params, fetch))
                return []
            raise AssertionError(sql)

        with patch.object(project_app, "query", side_effect=fake_query):
            response = self.client.post(
                "/welcome",
                data={
                    "csrf_token": token,
                    "palette": "ocean",
                    "font": "serif",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/")
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0][1], (17,))
        self.assertFalse(updates[0][2])
        cookies = "; ".join(response.headers.getlist("Set-Cookie"))
        self.assertIn("classcheck_palette=ocean", cookies)
        self.assertIn("classcheck_font=serif", cookies)
        with self.client.session_transaction() as session:
            self.assertEqual(session["user_id"], 17)
            self.assertNotIn("needs_appearance_onboarding", session)

    def test_post_invalid_values_fall_back_to_default(self):
        token = self.csrf_token()
        with patch.object(project_app, "query", return_value=[self.teacher]):
            response = self.client.post(
                "/welcome",
                data={
                    "csrf_token": token,
                    "palette": "hacked",
                    "font": "hacked",
                },
            )

        self.assertEqual(response.status_code, 302)
        cookies = "; ".join(response.headers.getlist("Set-Cookie"))
        self.assertIn("classcheck_palette=default", cookies)
        self.assertIn("classcheck_font=default", cookies)

    def test_post_requires_csrf_token(self):
        with patch.object(project_app, "query", return_value=[self.teacher]) as query:
            response = self.client.post(
                "/welcome",
                data={"palette": "ocean", "font": "serif"},
            )

        self.assertEqual(response.status_code, 400)
        query.assert_not_called()

    def test_update_failure_keeps_onboarding_pending(self):
        token = self.csrf_token()
        with self.client.session_transaction() as session:
            session["needs_appearance_onboarding"] = True

        def fake_query(sql, params=None, fetch=True):
            if "SELECT name, email" in sql:
                return [self.teacher]
            if "UPDATE teachers SET appearance_onboarded" in sql:
                raise psycopg2.OperationalError("database unavailable")
            raise AssertionError(sql)

        with patch.object(project_app, "query", side_effect=fake_query):
            response = self.client.post(
                "/welcome",
                data={
                    "csrf_token": token,
                    "palette": "forest",
                    "font": "readable",
                },
            )

        self.assertEqual(response.status_code, 503)
        with self.client.session_transaction() as session:
            self.assertTrue(session.get("needs_appearance_onboarding"))
        self.assertNotIn("classcheck_palette=forest", "; ".join(response.headers.getlist("Set-Cookie")))


class LoginOnboardingTests(unittest.TestCase):
    user = {
        "id": "de305d54-75b4-431b-adb2-eb6b9e546014",
        "email": "teacher@example.com",
        "email_confirmed_at": "2026-12-15T10:00:00Z",
        "user_metadata": {"name": "Test Teacher"},
    }

    def login(self, onboarded):
        client = project_app.app.test_client()
        login_html = client.get("/login").get_data(as_text=True)
        token = csrf_from(login_html)

        def fake_query(sql, params=None, fetch=True):
            if "INSERT INTO teachers" in sql:
                return [{"id": 17}]
            if "SELECT appearance_onboarded" in sql:
                return [{"appearance_onboarded": onboarded}]
            raise AssertionError(sql)

        with (
            patch.object(
                project_app,
                "auth_request",
                return_value={"access_token": "token", "user": self.user},
            ),
            patch.object(project_app, "query", side_effect=fake_query),
        ):
            response = client.post(
                "/login",
                data={
                    "email": "teacher@example.com",
                    "password": "Valid-password1!",
                    "csrf_token": token,
                },
            )
        return response, client

    def test_newly_confirmed_teacher_is_sent_to_welcome(self):
        response, client = self.login(onboarded=False)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/welcome")
        with client.session_transaction() as session:
            self.assertEqual(session["user_id"], 17)
            self.assertTrue(session.get("needs_appearance_onboarding"))

    def test_existing_teacher_goes_straight_to_dashboard(self):
        response, client = self.login(onboarded=True)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/")
        with client.session_transaction() as session:
            self.assertEqual(session["user_id"], 17)
            self.assertNotIn("needs_appearance_onboarding", session)


if __name__ == "__main__":
    unittest.main()
