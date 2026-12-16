import os
import unittest
from pathlib import Path
from unittest.mock import patch

from detectors.bert_classifier import DistilBertDetector
from detectors.perplexity import Perplexity

import i18n


ROOT = Path(__file__).resolve().parents[1]
CAUTION = i18n.translate(
    "en", "footer.caution"
)  # "AI detectors make mistakes, especially on short text ..."


with (
    patch.object(Perplexity, "__init__", lambda self: None),
    patch.object(DistilBertDetector, "__init__", lambda self: None),
    patch.dict(
        os.environ,
        {"SECRET_KEY": "accuracy-notice-test-secret-key-32-bytes"},
        clear=False,
    ),
):
    import app as project_app


class AccuracyNoticeTests(unittest.TestCase):
    def setUp(self):
        self.client = project_app.app.test_client()

    def test_global_layout_no_longer_contains_the_notice_sentence(self):
        for path in ("/login", "/register"):
            with self.subTest(path=path):
                html = self.client.get(path).get_data(as_text=True)
                self.assertNotIn(CAUTION, html)

    def test_footer_links_to_about_limits_on_every_page(self):
        for path in ("/login", "/register", "/about"):
            with self.subTest(path=path):
                html = self.client.get(path).get_data(as_text=True)
                self.assertIn('href="/about#limits"', html)
                self.assertIn(i18n.translate("en", "footer.about_scores"), html)

    def test_about_page_has_limits_section_with_full_text(self):
        response = self.client.get("/about")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('id="limits"', html)
        self.assertIn(i18n.translate("en", "about.limits_title"), html)
        self.assertIn(CAUTION, html)

    def test_analyze_page_carries_the_one_time_banner(self):
        analyze_html = (ROOT / "templates" / "analyze.html").read_text(encoding="utf-8")
        forms_js = (ROOT / "static" / "js" / "forms.js").read_text(encoding="utf-8")

        self.assertIn('id="accuracy-notice-banner"', analyze_html)
        self.assertIn('id="accuracy-notice-ack"', analyze_html)
        self.assertIn("notice_ack_v1", forms_js)

    def test_report_page_has_one_muted_about_link_under_the_heading(self):
        reports_html = (ROOT / "templates" / "reports.html").read_text(encoding="utf-8")

        self.assertEqual(reports_html.count("url_for('about')"), 1)
        self.assertIn('class="muted"><a href="{{ url_for(\'about\') }}#limits"', reports_html)


if __name__ == "__main__":
    unittest.main()
