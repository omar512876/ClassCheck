import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Flask

import helpers
import i18n
import room_i18n

ROOT = Path(__file__).resolve().parents[1]


class FriendlyCopyTests(unittest.TestCase):
    def test_i18n_parity(self):
        langs = i18n.TRANSLATIONS
        self.assertEqual(set(langs["en"]), set(langs["fr"]))
        self.assertEqual(set(langs["en"]), set(langs["ar"]))
        room = room_i18n.TRANSLATIONS
        self.assertEqual(set(room["en"]), set(room["fr"]))
        self.assertEqual(set(room["en"]), set(room["ar"]))

    def test_no_technical_jargon_in_key_messages(self):
        for lang in ("en", "fr", "ar"):
            for key in ("auth.login_failure", "reports_index.lead", "nav.room_3d"):
                value = i18n.TRANSLATIONS[lang][key]
                self.assertNotIn("Supabase", value)
            self.assertNotIn("3D files", room_i18n.TRANSLATIONS[lang]["room.index_lead"])
            self.assertNotIn("fichiers 3D", room_i18n.TRANSLATIONS[lang]["room.index_lead"])

    def test_nav_stays_on_one_line_on_desktop(self):
        css = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
        self.assertIn("flex-wrap: nowrap", css)
        self.assertIn("72rem", css)

    def test_login_failure_is_inline_401_not_403_page(self):
        app = Flask(__name__, template_folder=str(ROOT / "templates"))

        class FakeError(Exception):
            code = "invalid_credentials"
            status = 400

        with app.test_request_context("/login", method="POST"):
            with patch.object(
                helpers, "render_template", return_value="<login form>"
            ) as render:
                body, status = helpers.auth_error_response(FakeError(), "login")
        self.assertEqual(status, 401)
        self.assertEqual(body, "<login form>")
        self.assertEqual(render.call_args.args[0], "login.html")
        self.assertIn("wrong", render.call_args.kwargs["notice"])


if __name__ == "__main__":
    unittest.main()
