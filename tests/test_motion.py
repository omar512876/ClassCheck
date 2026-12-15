import os
import unittest
from pathlib import Path
from unittest.mock import patch

from detectors.bert_classifier import DistilBertDetector
from detectors.perplexity import Perplexity

with (
    patch.object(Perplexity, "__init__", lambda self: None),
    patch.object(DistilBertDetector, "__init__", lambda self: None),
    patch.dict(os.environ, {"SECRET_KEY": "motion-test-secret-key-at-least-32-bytes"}, clear=False),
    patch.dict(os.environ, {"DETECTOR_SECRET_KEY": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="}, clear=False),
):
    import app as project_app

ROOT = Path(__file__).resolve().parents[1]


class MascotMotionMacroTests(unittest.TestCase):
    def render(self, source, **context):
        with project_app.app.test_request_context("/"):
            template = project_app.app.jinja_env.from_string(source)
            return template.render(**context)

    def test_macro_wraps_inline_svg_and_defaults_to_lazy(self):
        html = self.render('{% from "_mascot.html" import mascot %}{{ mascot("happy", 110) }}')
        self.assertIn('class="mascot-wrap"', html)
        self.assertIn("<svg", html)
        self.assertIn("mascot mascot--happy", html)
        self.assertNotIn("loading=", html)
        self.assertNotIn("data-idle", html)

    def test_macro_idle_and_eager_variants(self):
        html = self.render(
            '{% from "_mascot.html" import mascot %}{{ mascot("happy", 180, idle=True, eager=True) }}'
        )
        self.assertNotIn("loading=", html)
        self.assertIn("data-idle", html)
        self.assertIn('width="180"', html)


class LayoutMotionTests(unittest.TestCase):
    def setUp(self):
        self.client = project_app.app.test_client()

    def test_login_loads_motion_js_once_and_marks_current_nav(self):
        html = self.client.get("/login").get_data(as_text=True)
        self.assertEqual(html.count("js/motion.js"), 1)
        self.assertIn("brand__mark", html)
        self.assertIn('aria-current="page"', html)


class AnalyzeLoadingTests(unittest.TestCase):
    def test_analyze_form_uses_data_loading_panel(self):
        client = project_app.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = 4
        with patch.object(project_app, "query", return_value=[]):
            html = client.get("/analyze").get_data(as_text=True)
        self.assertIn("data-loading", html)
        self.assertIn('id="loading"', html)
        self.assertIn("mascot mascot--thinking", html)
        self.assertNotIn("mascot-thinking.svg", html)
        self.assertNotIn("data-thinking", html)


class ResultsMotionTests(unittest.TestCase):
    def test_meters_count_up_and_cards_reveal(self):
        summary = {
            "average": 75.0, "band": "high", "headline": "Strong AI-like signals",
            "action": "Worth a closer look.", "confidence": "moderate", "reasons": [],
            "detector_count": 1, "spread": 0.0, "agree": True, "words": 300,
        }
        results = [{"name": "A", "description": "", "score": 75.0, "error": None, "source": "Built-in"}]
        with project_app.app.test_request_context("/"):
            template = project_app.app.jinja_env.get_template("results.html")
            html = template.render(results=results, custom_results=[], summary=summary)
        self.assertIn("meter__fill", html)
        self.assertIn("--v: 0.75", html)
        self.assertIn('data-count="75"', html)
        self.assertIn("data-reveal", html)


class DashboardMotionTests(unittest.TestCase):
    def test_only_first_six_classrooms_reveal_and_hero_mascot_idles(self):
        client = project_app.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = 4
        classrooms = [
            {"id": i, "name": f"Class {i}", "school_year": "2026", "student_count": 1}
            for i in range(1, 9)
        ]
        with patch.object(project_app, "query", return_value=classrooms):
            html = client.get("/").get_data(as_text=True)
        self.assertEqual(html.count("data-reveal"), 6)
        self.assertIn("data-idle", html)
        self.assertIn('class="hl"', html)


class MotionBudgetTests(unittest.TestCase):
    def test_motion_css_covers_reduced_motion_and_print_without_will_change(self):
        css = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
        motion = css.split("Motion: compositor-only", 1)[1]
        self.assertIn("@media (prefers-reduced-motion: reduce)", motion)
        self.assertIn("@media print", motion)
        self.assertIn(".js [data-reveal]", motion)
        self.assertNotIn("will-change", motion)

    def test_motion_js_stays_small_and_uses_no_forbidden_mechanisms(self):
        js_path = ROOT / "static" / "js" / "motion.js"
        js = js_path.read_text(encoding="utf-8")
        self.assertLess(js_path.stat().st_size, 4096)
        self.assertIn("IntersectionObserver", js)
        self.assertIn("prefers-reduced-motion", js)
        for forbidden in ("setInterval", "mousemove", "pointermove", "addEventListener('scroll'"):
            self.assertNotIn(forbidden, js)


if __name__ == "__main__":
    unittest.main()
