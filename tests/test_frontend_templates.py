import unittest
from pathlib import Path

from flask import Flask, render_template, session
from flask_wtf.csrf import CSRFProtect

import i18n


ROOT = Path(__file__).resolve().parents[1]
app = Flask(
    __name__,
    template_folder=str(ROOT / "templates"),
    static_folder=str(ROOT / "static"),
)
app.secret_key = "template-test-secret-key-at-least-32-bytes"
CSRFProtect(app)
app.jinja_env.globals["t"] = lambda key, **values: i18n.translate("en", key, **values)
app.jinja_env.globals["format_date"] = i18n.format_date
app.jinja_env.globals["current_lang"] = "en"
app.jinja_env.globals["is_rtl"] = False
for endpoint, rule in (
    ("dashboard", "/"),
    ("about", "/about"),
    ("login", "/login"),
    ("register", "/register"),
    ("forgot_password", "/forgot-password"),
    ("resend_confirmation", "/resend"),
    ("logout", "/logout"),
    ("profile", "/profile"),
    ("reset_password", "/profile/password-reset"),
    ("appearance", "/profile/appearance"),
    ("complete_password_reset", "/password-reset"),
    ("delete_account", "/profile/delete"),
    ("export_my_data", "/profile/export"),
    ("analyze", "/analyze"),
    ("add_classroom", "/classrooms/add"),
    ("detector_settings.index", "/settings/detectors"),
    ("reports.index", "/reports"),
    ("room.index", "/room"),
):
    app.add_url_rule(rule, endpoint=endpoint, view_func=lambda: "")
for endpoint, rule in (("assignments.index", "/assignments"), ("assignments.new", "/assignments/new")):
    app.add_url_rule(rule, endpoint=endpoint, view_func=lambda: "")
app.add_url_rule(
    "/classrooms/<int:classroom_id>/students/add",
    endpoint="add_students",
    view_func=lambda classroom_id: "",
)
app.add_url_rule(
    "/room/class/<int:classroom_id>",
    endpoint="room.class_room",
    view_func=lambda classroom_id: "",
)
app.add_url_rule(
    "/classrooms/<int:classroom_id>",
    endpoint="classroom_detail",
    view_func=lambda classroom_id: "",
)


class FrontendTemplateTests(unittest.TestCase):
    def render(self, template, **context):
        with app.test_request_context("/"):
            return render_template(template, **context)

    def test_dashboard_renders_empty_state_and_dynamic_classrooms(self):
        empty_html = self.render("dashboard.html", classrooms=[])
        self.assertIn("Create your first classroom", empty_html)

        html = self.render(
            "dashboard.html",
            classrooms=[
                {
                    "id": 12,
                    "name": "English",
                    "school_year": "2026-2027",
                    "student_count": 24,
                }
            ],
        )
        self.assertIn("English", html)
        self.assertIn("2026-2027", html)
        self.assertIn("24", html)
        self.assertIn("/classrooms/12/students/add", html)
        self.assertNotIn("AP English Lit", html)

    def test_classroom_and_student_forms_keep_backend_field_names(self):
        classroom_html = self.render("add_classroom.html")
        self.assertIn('name="name"', classroom_html)
        self.assertIn('name="school_year"', classroom_html)
        self.assertIn('action="/classrooms/add"', classroom_html)
        self.assertIn('name="csrf_token"', classroom_html)

        students_html = self.render(
            "add_students.html",
            classroom={"id": 12, "name": "English"},
        )
        self.assertIn("Add students to English", students_html)
        self.assertIn("data-autogrow", students_html)  # single box that grows with each Enter
        self.assertIn('rows="1"', students_html)
        self.assertIn('name="names"', students_html)
        self.assertIn('action="/classrooms/12/students/add"', students_html)
        self.assertIn('name="csrf_token"', students_html)

    def test_analyze_and_auth_forms_keep_their_post_fields(self):
        analyze_html = self.render("analyze.html")
        self.assertIn('name="input_text"', analyze_html)
        self.assertIn('action="/analyze"', analyze_html)
        self.assertIn('name="csrf_token"', analyze_html)

        login_html = self.render("login.html")
        self.assertIn('name="email"', login_html)
        self.assertIn('name="password"', login_html)
        self.assertIn('action="/login"', login_html)
        self.assertIn('name="csrf_token"', login_html)

        register_html = self.render("register.html")
        for field in ("username", "email", "password", "confirmation"):
            self.assertIn(f'name="{field}"', register_html)
        self.assertIn('action="/register"', register_html)
        self.assertIn('name="csrf_token"', register_html)

    def test_error_page_renders_dynamic_message(self):
        html = self.render("apology.html", code=404, message="Page not found.")
        self.assertIn("404", html)
        self.assertIn("Page not found.", html)

    def test_profile_template_uses_account_data_and_protected_actions(self):
        html = self.render(
            "profile.html",
            teacher={"name": "Teacher Name", "email": "teacher@example.com"},
        )

        self.assertIn("Teacher Name", html)
        self.assertIn("teacher@example.com", html)
        self.assertIn('action="/profile/password-reset"', html)
        self.assertIn('action="/profile/delete"', html)
        self.assertIn('href="/profile/export"', html)
        self.assertIn('action="/profile/appearance"', html)
        self.assertIn('name="font" value="default" checked', html)
        self.assertIn('name="palette" value="default" checked', html)
        self.assertIn('name="palette" value="ocean"', html)
        self.assertIn('name="font" value="serif"', html)
        self.assertIn('name="confirm_delete"', html)
        self.assertIn('name="confirm_logout"', html)
        self.assertIn('name="confirm_password_reset"', html)
        self.assertIn('name="confirm_username"', html)
        self.assertEqual(html.count("data-confirm-form"), 3)
        self.assertEqual(html.count("<dialog"), 3)
        self.assertIn("Are you sure you want to sign out?", html)
        self.assertIn(
            "Are you sure you want us to email you a password reset link?", html
        )
        self.assertIn("I understand that deleting my account is permanent.", html)
        self.assertIn("Type your username (Teacher Name) to confirm", html)
        self.assertNotIn("data-delete-confirm", html)
        self.assertNotIn("End your current session on this device.", html)
        self.assertNotIn("Password and account actions that need extra care.", html)
        self.assertIn('action="/logout" method="post"', html)
        self.assertEqual(html.count('name="csrf_token"'), 4)
        self.assertIn('href="/settings/detectors"', html)
        self.assertIn('id="danger-title"', html)
        self.assertIn("account-dangerzone", html)

        # Account order: info, detectors, appearance, language, sign out,
        # then the danger zone holding password security and account deletion.
        account_order = [
            html.index(marker)
            for marker in (
                'id="account-name"',
                'id="detectors-title"',
                'id="appearance-title"',
                'id="language-title"',
                'id="logout-title"',
                'id="danger-title"',
                'id="password-title"',
                'id="delete-title"',
            )
        ]
        self.assertEqual(account_order, sorted(account_order))

    def test_signed_in_navigation_has_profile_icon_without_logout_form(self):
        with app.test_request_context("/"):
            session["user_id"] = 12
            html = render_template("layout.html")

        self.assertIn('class="profile-icon" href="/profile"', html)
        self.assertIn('aria-label="Account"', html)
        self.assertNotIn('href="/profile">Account</a>', html)
        self.assertNotIn('href="/settings/detectors"', html)
        self.assertNotIn('action="/logout"', html)

    def test_forms_js_opens_confirmation_dialogs_instead_of_submitting(self):
        js = (ROOT / "static" / "js" / "forms.js").read_text(encoding="utf-8")

        self.assertIn("data-confirm-form", js)
        self.assertIn("showModal", js)
        self.assertIn("data-confirm-submit", js)
        self.assertNotIn("window.confirm", js)

    def test_password_reset_template_posts_token_with_csrf(self):
        html = self.render(
            "password_reset.html",
            token_hash="one-time-token",
        )

        self.assertIn('action="/password-reset"', html)
        self.assertIn('name="token_hash" value="one-time-token"', html)
        self.assertIn('name="password"', html)
        self.assertIn('name="confirmation"', html)
        self.assertIn('name="csrf_token"', html)

    def test_i18n_key_parity_and_localized_dates(self):
        en = set(i18n.TRANSLATIONS["en"])
        for lang in ("fr", "ar"):
            self.assertEqual(en, set(i18n.TRANSLATIONS[lang]), lang)
        from datetime import date

        day = date(2026, 12, 15)
        self.assertEqual(i18n.format_date(day, "en"), "15 Dec 2026")
        self.assertEqual(i18n.format_date(day, "fr"), "15 déc. 2026")
        self.assertEqual(i18n.format_date(day, "ar"), "15 ديسمبر 2026")
        self.assertEqual(i18n.format_date("2026-12-15", "ar"), "15 ديسمبر 2026")
        self.assertEqual(i18n.format_date(None, "ar"), "")

    def test_nav_is_one_line_and_assignments_labels_localized(self):
        css = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
        self.assertNotIn(".site-nav { order: 3; flex-basis: 100%; flex-wrap: wrap;", css)
        self.assertIn("overflow-x: auto", css)
        tpl = (ROOT / "templates" / "assignments.html").read_text(encoding="utf-8")
        self.assertNotIn('data-label="Created"', tpl)
        self.assertNotIn("strftime", tpl)
        self.assertIn("format_date(a.created_at)", tpl)


if __name__ == "__main__":
    unittest.main()
