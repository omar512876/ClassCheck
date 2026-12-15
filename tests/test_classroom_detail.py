import os
import unittest
from unittest.mock import patch

from detectors.bert_classifier import DistilBertDetector
from detectors.perplexity import Perplexity

with (
    patch.object(Perplexity, "__init__", lambda self: None),
    patch.object(DistilBertDetector, "__init__", lambda self: None),
    patch.dict(os.environ, {"SECRET_KEY": "classroom-detail-test-secret-key-32b"}, clear=False),
    patch.dict(os.environ, {"DETECTOR_SECRET_KEY": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="}, clear=False),
):
    import app as project_app


class FakeDB:
    def __init__(self, *routes):
        self.routes = list(routes)
        self.calls = []

    def __call__(self, sql, params=None, fetch=True):
        self.calls.append((sql, params, fetch))
        for fragment, rows in self.routes:
            if fragment in sql:
                return rows
        return []


CLASSROOM = {"id": 9, "name": "English 10", "school_year": "2026-2027", "teacher_id": 4}
STUDENTS = [{"id": 1, "name": "Ana Adams"}, {"id": 2, "name": "Ben Brown"}]


class ClassroomDetailTests(unittest.TestCase):
    def setUp(self):
        self.client = project_app.app.test_client()
        with self.client.session_transaction() as session:
            session["user_id"] = 4

    def detail_db(self, students):
        return FakeDB(
            ("FROM classrooms WHERE id = %s", [CLASSROOM]),
            ("FROM students WHERE classroom_id = %s", students),
        )

    def test_detail_lists_students_with_add_and_report_links(self):
        with patch.object(project_app, "query", self.detail_db(STUDENTS)):
            response = self.client.get("/classrooms/9")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("English 10", html)
        self.assertIn("Ana Adams", html)
        self.assertIn("Ben Brown", html)
        self.assertIn('href="/classrooms/9/students/add"', html)
        self.assertIn('href="/reports/class/9?open=student-1"', html)

    def test_detail_is_404_for_a_classroom_the_teacher_does_not_own(self):
        db = FakeDB(("FROM classrooms WHERE id = %s", []))
        with patch.object(project_app, "query", db):
            response = self.client.get("/classrooms/9")
        self.assertEqual(response.status_code, 404)

    def test_detail_shows_empty_state_without_students(self):
        with patch.object(project_app, "query", self.detail_db([])):
            response = self.client.get("/classrooms/9")
        self.assertEqual(response.status_code, 200)
        self.assertIn("No students yet", response.get_data(as_text=True))

    def test_dashboard_count_alone_links_to_the_detail_page(self):
        db = FakeDB(
            ("COUNT(s.id) AS student_count", [
                {"id": 9, "name": "English 10", "school_year": "2026-2027", "student_count": 2}
            ]),
        )
        with patch.object(project_app, "query", db):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        # Only the student count links to the detail page; the name stays plain text.
        self.assertEqual(html.count('href="/classrooms/9"'), 1)
        self.assertIn('aria-label="View students in English 10"', html)
        self.assertIn('<th scope="row">English 10</th>', html)


if __name__ == "__main__":
    unittest.main()
