import os
import unittest
from unittest.mock import patch

from detectors.bert_classifier import DistilBertDetector
from detectors.perplexity import Perplexity

with (
    patch.object(Perplexity, "__init__", lambda self: None),
    patch.object(DistilBertDetector, "__init__", lambda self: None),
    patch.dict(os.environ, {"SECRET_KEY": "brand-test-secret-key-at-least-32-bytes"}, clear=False),
    patch.dict(os.environ, {"DETECTOR_SECRET_KEY": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="}, clear=False),
):
    import app as project_app


def summary(**overrides):
    base = {
        "average": 50.0, "band": "mid", "headline": "Mixed signals",
        "action": "Worth a closer look.", "confidence": "moderate", "reasons": [],
        "detector_count": 2, "spread": 5.0, "agree": True, "words": 300,
    }
    base.update(overrides)
    return base


class BrandPageTests(unittest.TestCase):
    def setUp(self):
        self.client = project_app.app.test_client()

    def test_missing_url_returns_404_with_caution_mascot(self):
        response = self.client.get("/this-page-does-not-exist")
        self.assertEqual(response.status_code, 404)
        html = response.get_data(as_text=True)
        self.assertIn("This page wandered off", html)
        self.assertIn("mascot mascot--caution", html)
        self.assertIn("art-primary", html)
        self.assertNotIn("mascot-caution.svg", html)
        self.assertIn("<title>ClassCheck | Error 404</title>", html)

    def test_login_page_has_favicon_brand_and_one_happy_mascot(self):
        response = self.client.get("/login")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('rel="icon" type="image/svg+xml"', html)
        self.assertIn("/static/img/favicon.svg", html)
        self.assertIn('class="brand__mark"', html)
        self.assertNotIn('src="/static/img/logo-mark.svg"', html)
        self.assertIn("art-primary", html)
        self.assertIn('<span class="brand__name">ClassCheck</span>', html)
        self.assertEqual(html.count('class="mascot mascot--happy"'), 1)

    def test_register_page_shows_happy_mascot_once(self):
        response = self.client.get("/register")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('class="brand__mark"', html)
        self.assertNotIn('src="/static/img/logo-mark.svg"', html)
        self.assertEqual(html.count('class="mascot mascot--happy"'), 1)


class MascotMacroTests(unittest.TestCase):
    def render(self, source, **context):
        with project_app.app.test_request_context("/"):
            template = project_app.app.jinja_env.from_string(source)
            return template.render(**context)

    def test_macro_renders_the_right_inline_svg_per_pose(self):
        source = '{% from "_mascot.html" import mascot %}{{ mascot(pose) }}'
        for pose in ("happy", "thinking", "caution"):
            html = self.render(source, pose=pose)
            self.assertIn(f"mascot mascot--{pose}", html)
            self.assertIn("<svg", html)
            self.assertIn("art-primary", html)
            self.assertNotIn("static/img/mascot", html)

    def test_macro_unknown_pose_falls_back_to_happy(self):
        source = '{% from "_mascot.html" import mascot %}{{ mascot(pose) }}'
        self.assertIn("mascot mascot--happy", self.render(source, pose="detective"))

    def test_empty_state_macro_renders_mascot_message_and_action(self):
        html = self.render(
            '{% from "_mascot.html" import empty_state %}'
            '{{ empty_state("Nothing here yet", "Try adding one.", action_url="/new", action_label="Add one") }}'
        )
        self.assertIn("mascot mascot--happy", html)
        self.assertIn("Nothing here yet", html)
        self.assertIn("Try adding one.", html)
        self.assertIn('href="/new"', html)
        self.assertIn("Add one", html)


class ResultsCautionTests(unittest.TestCase):
    def render_results(self, **context):
        with project_app.app.test_request_context("/"):
            template = project_app.app.jinja_env.get_template("results.html")
            return template.render(**context)

    def test_caution_mascot_shows_on_detector_error(self):
        html = self.render_results(
            results=[{"name": "A", "description": "", "score": None, "error": "boom"}],
            custom_results=[],
            summary=summary(average=None, band=None, headline=None, action=None, confidence=None),
        )
        self.assertIn("mascot mascot--caution", html)
        self.assertIn("could not read one of the detectors", html)

    def test_caution_mascot_shows_on_very_short_text(self):
        html = self.render_results(
            results=[{"name": "A", "description": "", "score": 50.0, "error": None}],
            custom_results=[],
            summary=summary(words=12),
        )
        self.assertIn("mascot mascot--caution", html)
        self.assertIn("Checky needs a bit more text to be useful.", html)

    def test_no_caution_mascot_on_a_clean_result(self):
        html = self.render_results(
            results=[{"name": "A", "description": "", "score": 50.0, "error": None}],
            custom_results=[],
            summary=summary(words=300),
        )
        self.assertNotIn("mascot--caution", html)
        self.assertNotIn("needs a bit more text", html)


if __name__ == "__main__":
    unittest.main()
