import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Flask

import i18n
import room
import room_i18n


ROOT = Path(__file__).resolve().parents[1]


def make_app():
    app = Flask(
        __name__,
        template_folder=str(ROOT / "templates"),
        static_folder=str(ROOT / "static"),
    )
    app.secret_key = "room-test-secret-key-at-least-32-bytes-long"
    app.jinja_env.globals["t"] = lambda key, **values: i18n.translate("en", key, **values)
    app.jinja_env.globals["current_lang"] = "en"
    app.jinja_env.globals["is_rtl"] = False
    app.jinja_env.globals["get_flashed_messages"] = lambda: []

    def stub(endpoint, rule, **kwargs):
        app.add_url_rule(rule, endpoint=endpoint, view_func=lambda **kw: "", **kwargs)

    stub("dashboard", "/")
    stub("about", "/about")
    stub("login", "/login")
    stub("register", "/register")
    stub("forgot_password", "/forgot-password")
    stub("resend_confirmation", "/resend")
    stub("logout", "/logout")
    stub("profile", "/profile")
    stub("reset_password", "/profile/password-reset")
    stub("appearance", "/profile/appearance")
    stub("complete_password_reset", "/password-reset")
    stub("delete_account", "/profile/delete")
    stub("export_my_data", "/profile/export")
    stub("analyze", "/analyze")
    stub("add_classroom", "/classrooms/add")
    stub("assignments.index", "/assignments")
    stub("reports.index", "/reports")
    stub("reports.class_page", "/reports/class/<int:classroom_id>")
    stub("legal_page", "/<slug>")
    app.register_blueprint(room.bp)
    return app


PAYLOAD = {
    "header": {"title": "3 EE G5", "context": {"school_year": "2026-2027"}},
    "summary": {"students": 1},
    "breakdown": {"assignments": [], "distribution": {}},
    "items": [{"id": 1, "name": "<script>alert(1)</script>", "average": 10, "cells": []}],
    "meta": {},
}


class RoomTests(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.client = self.app.test_client()

    def login(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 7

    def test_room_requires_login(self):
        self.assertEqual(self.client.get("/room").status_code, 302)
        self.assertEqual(self.client.get("/room/class/3").status_code, 302)

    def test_index_lists_only_teacher_classrooms(self):
        self.login()
        rows = [{"id": 3, "name": "3 EE G5", "school_year": "2026-2027",
                 "student_count": 24, "assignment_count": 4}]
        with patch.object(room, "query", return_value=rows) as query:
            response = self.client.get("/room")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"3 EE G5", response.data)
        self.assertIn(b"/room/class/3", response.data)
        # Teacher-scoped, parameterized.
        sql, params = query.call_args.args
        self.assertIn("c.teacher_id = %s", sql)
        self.assertEqual(params, (7,))
        # Index stays lean: no 3D assets until a room is opened.
        self.assertNotIn(b"three.min.js", response.data)
        self.assertNotIn(b"room.js", response.data)

    def test_class_room_uses_real_payload_and_escapes_names(self):
        self.login()
        with patch.object(room.reports, "_build", return_value=PAYLOAD) as build:
            response = self.client.get("/room/class/3")
        self.assertEqual(response.status_code, 200)
        build.assert_called_once_with("class", 3, 7, offset=0, limit=room.reports.GRID_LIMIT)
        self.assertIn(b"three.min.js", response.data)
        self.assertIn(b"room.js", response.data)
        # Student name is JSON-embedded, never raw HTML.
        self.assertNotIn(b"<script>alert(1)</script>", response.data)

    def test_class_room_404_for_other_teachers_class(self):
        self.login()
        with patch.object(room.reports, "_build", return_value=None):
            self.assertEqual(self.client.get("/room/class/999").status_code, 404)

    def test_room_i18n_key_parity(self):
        counts = {lang: len(keys) for lang, keys in room_i18n.TRANSLATIONS.items()}
        self.assertEqual(set(counts), {"en", "fr", "ar"})
        self.assertEqual(len(set(counts.values())), 1)

    def test_room_js_has_no_inner_html(self):
        js = (ROOT / "static" / "js" / "room.js").read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", js)


if __name__ == "__main__":
    unittest.main()
