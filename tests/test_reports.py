import io
import json
import os
import re
import unittest
import zipfile
from contextlib import contextmanager
from datetime import date, datetime, timezone
from unittest.mock import patch

from detectors.bert_classifier import DistilBertDetector
from detectors.perplexity import Perplexity

import analysis_runs
import reporting
import rollups
import scoring

with (
    patch.object(Perplexity, "__init__", lambda self: None),
    patch.object(DistilBertDetector, "__init__", lambda self: None),
    patch.dict(os.environ, {"SECRET_KEY": "reports-test-secret-key-at-least-32-bytes"}, clear=False),
    patch.dict(os.environ, {"DETECTOR_SECRET_KEY": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="}, clear=False),
):
    import app as project_app
    import reports


class FakeDB:
    def __init__(self, *routes):
        self.routes = list(routes)
        self.calls = []

    def __call__(self, sql, params=None, fetch=True):
        self.calls.append((" ".join(sql.split()), params, fetch))
        for fragment, rows in self.routes:
            if fragment in sql:
                return rows(params) if callable(rows) else rows
        return []

    def ran(self, fragment):
        return [call for call in self.calls if fragment in call[0]]


def assignment(number=1, title="Essay", due=date(2026, 9, 1)):
    return {
        "id": number,
        "title": title,
        "due_date": due,
        "assignment_created_at": datetime(2026, 8, 20, 9, 0, tzinfo=timezone.utc),
    }


def student(number=1, name="Alice Adams"):
    return {"id": number, "name": name}


def cell_row(student_id=1, student_name="Alice Adams", assignment_id=1,
             score=50.0, spread=5.0, status="analyzed",
             submitted_at=None, run_version=1, submission_id=None):
    return {
        "submission_id": submission_id if submission_id is not None else 100 + assignment_id,
        "assignment_id": assignment_id,
        "student_id": student_id,
        "student_name": student_name,
        "workflow_status": status,
        "submitted_at": submitted_at or datetime(2026, 9, 1, 10, 0, tzinfo=timezone.utc),
        "analyzed_at": datetime(2026, 9, 2, 10, 0, tzinfo=timezone.utc),
        "submission_created_at": datetime(2026, 9, 1, 10, 0, tzinfo=timezone.utc),
        "run_version": run_version,
        "run_score": score,
        "run_spread": spread,
        "run_confidence": "moderate",
        "run_agree": spread <= 30,
        "run_created_at": datetime(2026, 9, 2, 10, 0, tzinfo=timezone.utc),
        "legacy_score": score,
        "legacy_band": "mid",
        "legacy_confidence": "moderate",
        "has_text": True,
    }


class BandTests(unittest.TestCase):
    def test_report_bands_use_30_and_60(self):
        self.assertEqual(reporting.report_band(None), "missing")
        self.assertEqual(reporting.report_band(True), "missing")
        self.assertEqual(reporting.report_band(0), "low")
        self.assertEqual(reporting.report_band(29.9), "low")
        self.assertEqual(reporting.report_band(30), "mixed")
        self.assertEqual(reporting.report_band(59.9), "mixed")
        self.assertEqual(reporting.report_band(60), "mixed")
        self.assertEqual(reporting.report_band(60.1), "high")
        self.assertEqual(reporting.report_band(100), "high")

    def test_labels_are_neutral_and_never_say_cheating(self):
        self.assertEqual(reporting.band_label("low"), "Low")
        self.assertEqual(reporting.band_label("mixed"), "Mixed")
        self.assertEqual(reporting.band_label("high"), "High signal")
        self.assertEqual(reporting.band_label("missing"), "Missing")
        self.assertNotIn("cheat", reporting.DISCLAIMER.lower())
        self.assertIn("not proof", reporting.DISCLAIMER.lower())


class CellTests(unittest.TestCase):
    def test_missing_excluded_failed_and_pending_cells(self):
        essay = assignment()

        missing = reporting._cell(essay, None)
        self.assertEqual(missing["band"], "missing")
        self.assertEqual(missing["status_label"], "Missing")
        self.assertTrue(missing["missing"])

        excluded = reporting._cell(essay, cell_row(status="excluded", score=None))
        self.assertEqual(excluded["status"], "excluded")
        self.assertFalse(excluded["missing"])

        failed = reporting._cell(essay, cell_row(status="failed", score=None))
        self.assertEqual(failed["status_label"], "Analysis failed")
        self.assertTrue(failed["missing"])

        pending = reporting._cell(essay, cell_row(status="captured", score=None))
        self.assertEqual(pending["status_label"], "Not analyzed")
        self.assertTrue(pending["missing"])

    def test_excluded_cell_ignores_any_stored_score_or_spread(self):
        excluded = reporting._cell(
            assignment(), cell_row(status="excluded", score=88.0, spread=42.0),
        )
        self.assertEqual(excluded["status"], "excluded")
        self.assertIsNone(excluded["score"])
        self.assertIsNone(excluded["spread"])
        self.assertEqual(excluded["band"], "missing")
        self.assertFalse(excluded["missing"])
        self.assertFalse(excluded["disagree"])
        self.assertFalse(excluded["needs_attention"])

    def test_late_and_disagreement_flags(self):
        essay = assignment(due=date(2026, 9, 1))
        late = reporting._cell(essay, cell_row(
            submitted_at=datetime(2026, 9, 3, 10, 0, tzinfo=timezone.utc)
        ))
        self.assertEqual(late["status"], "late")
        self.assertEqual(late["status_label"], "Late")

        disagreeing = reporting._cell(essay, cell_row(score=75.0, spread=42.0))
        self.assertTrue(disagreeing["disagree"])
        self.assertTrue(disagreeing["needs_attention"])

    def test_legacy_score_is_used_when_no_run_exists(self):
        row = cell_row(score=None, run_version=None)
        row["legacy_score"] = 64.0
        cell = reporting._cell(assignment(), row)
        self.assertEqual(cell["score"], 64.0)
        self.assertEqual(cell["band"], "high")
        self.assertIsNone(cell["run_version"])


class ClassAssemblyTests(unittest.TestCase):
    def make_report(self, offset=0, limit=500):
        assignments = [
            assignment(1, "Narrative", date(2026, 9, 1)),
            assignment(2, "Analysis", date(2026, 9, 8)),
            assignment(3, "Reflection", date(2026, 9, 15)),
        ]
        students = [student(1, "Alice Adams"), student(2, "Bob Brown")]
        rows = [
            cell_row(1, "Alice Adams", 1, score=20.0, spread=4.0),
            cell_row(1, "Alice Adams", 2, score=80.0, spread=44.0),
            cell_row(2, "Bob Brown", 1, score=50.0, spread=10.0),
            cell_row(2, "Bob Brown", 3, score=70.0, spread=8.0),
        ]
        classroom = {"id": 9, "name": "English 10", "school_year": "2026-2027"}
        return reporting.assemble_class_report(
            classroom, assignments, students, rows, offset=offset, limit=limit,
            generated_at=datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc),
        )

    def test_envelope_has_header_summary_breakdown_items_meta(self):
        report = self.make_report()
        self.assertEqual(set(report), {"header", "summary", "breakdown", "items", "meta"})
        self.assertEqual(report["header"]["title"], "English 10")
        self.assertEqual(report["header"]["scope"], "class")
        self.assertEqual(report["summary"]["students"], 2)
        self.assertEqual(report["summary"]["assignments"], 3)
        self.assertEqual(report["summary"]["missing"], 2)
        self.assertEqual(report["breakdown"]["distribution"],
                         {"low": 1, "mixed": 1, "high": 2, "missing": 2})
        self.assertEqual(report["meta"]["bands"]["low_max"], 30)
        self.assertEqual(report["meta"]["bands"]["high_min"], 60)
        self.assertIn("not proof", report["meta"]["disclaimer"].lower())

    def test_cell_baseline_change_and_disagreement_are_visible(self):
        report = self.make_report()
        alice = report["items"][0]
        self.assertEqual(alice["name"], "Alice Adams")
        first, second, third = alice["cells"]
        self.assertIsNone(first["baseline"])
        self.assertEqual(second["baseline"], 20.0)
        self.assertEqual(second["delta"], 60.0)
        self.assertTrue(second["changed"])
        self.assertTrue(second["disagree"])
        self.assertTrue(second["needs_attention"])
        self.assertEqual(third["band"], "missing")

        attention = report["breakdown"]["needs_attention"]
        self.assertEqual(len(attention), 2)
        self.assertEqual(attention[0]["reason"], "Detectors disagree")

    def test_pagination_windows_students_and_reports_total(self):
        report = self.make_report(offset=1, limit=1)
        self.assertEqual(len(report["items"]), 1)
        self.assertEqual(report["items"][0]["name"], "Bob Brown")
        self.assertEqual(report["meta"]["window"], {
            "offset": 1, "limit": 1, "total": 2, "returned": 1,
        })
        # Summary is still computed over the whole class, not just the window.
        self.assertEqual(report["summary"]["students"], 2)
        self.assertEqual(report["summary"]["high"], 2)

    def test_build_class_report_checks_teacher_ownership_first(self):
        db = FakeDB()
        self.assertIsNone(reporting.build_class_report(9, 4, query_fn=db))
        sql, params, _ = db.calls[0]
        self.assertIn("WHERE id = %s AND teacher_id = %s", sql)
        self.assertEqual(params, (9, 4))


class StudentAndAssignmentTests(unittest.TestCase):
    def test_student_report_uses_own_earlier_work_as_baseline(self):
        assignments = [
            assignment(1, "Narrative", date(2026, 9, 1)),
            assignment(2, "Analysis", date(2026, 9, 8)),
        ]
        rows = [
            cell_row(1, "Alice Adams", 1, score=20.0),
            cell_row(1, "Alice Adams", 2, score=80.0),
        ]
        report = reporting.assemble_student_report(
            student(1, "Alice Adams"),
            {"id": 9, "name": "English 10"},
            assignments,
            rows,
            generated_at=datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(report["header"]["scope"], "student")
        self.assertEqual(report["summary"]["average"], 50.0)
        self.assertEqual(report["breakdown"]["baseline_change"]["earlier_average"], 20.0)
        self.assertEqual(report["breakdown"]["baseline_change"]["latest_score"], 80.0)
        self.assertTrue(report["breakdown"]["baseline_change"]["changed"])
        self.assertEqual([point["score"] for point in report["breakdown"]["trend"]], [20.0, 80.0])

    def test_assignment_report_sorts_outliers_and_lists_missing(self):
        essay = assignment(2, "Analysis", date(2026, 9, 8))
        students = [student(1, "Alice Adams"), student(2, "Bob Brown"), student(3, "Cara Cole")]
        rows = [
            cell_row(1, "Alice Adams", 2, score=82.0),
            cell_row(2, "Bob Brown", 2, score=35.0),
        ]
        report = reporting.assemble_assignment_report(
            essay,
            [{"id": 9, "name": "English 10"}],
            students,
            rows,
            baselines={1: 40.0, 2: 50.0},
            generated_at=datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(report["header"]["scope"], "assignment")
        self.assertEqual(report["summary"]["students"], 3)
        self.assertEqual(report["summary"]["high"], 1)
        self.assertEqual(report["breakdown"]["outliers"][0]["student_name"], "Alice Adams")
        self.assertTrue(report["items"][0]["changed"])
        self.assertEqual(report["breakdown"]["missing"][0]["student_name"], "Cara Cole")


class BatchBuilderTests(unittest.TestCase):
    def test_class_student_reports_are_built_from_one_class_pass(self):
        db = FakeDB(
            ("FROM classrooms WHERE id = %s AND teacher_id = %s",
             [{"id": 9, "name": "English 10", "school_year": "2026-2027"}]),
            ("FROM assignments a", [
                assignment(1, "Narrative", date(2026, 9, 1)),
                assignment(2, "Analysis", date(2026, 9, 8)),
            ]),
            ("FROM students WHERE classroom_id",
             [student(1, "Alice Adams"), student(2, "Bob Brown")]),
            ("FROM submissions sub", [
                cell_row(1, "Alice Adams", 1, score=20.0, submission_id=201),
                cell_row(1, "Alice Adams", 2, score=80.0, submission_id=202),
                cell_row(2, "Bob Brown", 1, score=50.0, submission_id=203),
            ]),
        )
        built = reporting.build_class_student_reports(9, 4, query_fn=db)
        self.assertEqual([item[0]["name"] for item in built], ["Alice Adams", "Bob Brown"])
        alice = built[0][1]
        self.assertEqual(alice["header"]["scope"], "student")
        self.assertEqual(alice["header"]["title"], "Alice Adams")
        self.assertEqual(alice["summary"]["average"], 50.0)
        self.assertTrue(alice["breakdown"]["baseline_change"]["changed"])
        self.assertEqual([point["score"] for point in alice["breakdown"]["trend"]], [20.0, 80.0])
        self.assertEqual(len(db.calls), 4)

    def test_assignment_submission_reports_fetch_runs_in_bulk(self):
        def rows(params=None):
            first = cell_row(1, "Alice Adams", 2, score=82.0, submission_id=201)
            first.update({"status": "analyzed", "word_count": 300, "text_source": "manual",
                          "classroom_name": "English 10", "classroom_id": 9, "confidence": "moderate"})
            second = cell_row(2, "Bob Brown", 2, score=40.0, submission_id=202)
            second.update({"status": "analyzed", "word_count": 200, "text_source": "manual",
                           "classroom_name": "English 10", "classroom_id": 9, "confidence": "moderate"})
            return [first, second]

        db = FakeDB(
            ("FROM assignments WHERE id = %s AND teacher_id = %s",
             [assignment(2, "Analysis", date(2026, 9, 8))]),
            ("FROM classrooms c", [{"id": 9, "name": "English 10"}]),
            ("FROM students st JOIN classrooms c", [student(1, "Alice Adams"), student(2, "Bob Brown")]),
            ("sub.word_count, sub.text_source", rows),
            ("SELECT sub.student_id, sub.assignment_id, a.due_date", []),
            ("FROM analysis_runs", [
                {"id": 8, "submission_id": 201, "version": 2, "overall_score": 82.0,
                 "band": "high", "confidence": "moderate", "spread": 8.0, "agree": True,
                 "words": 300, "created_at": datetime(2026, 9, 9, 10, 0, tzinfo=timezone.utc)},
                {"id": 7, "submission_id": 201, "version": 1, "overall_score": 50.0,
                 "band": "mid", "confidence": "moderate", "spread": 4.0, "agree": True,
                 "words": 300, "created_at": datetime(2026, 9, 8, 10, 0, tzinfo=timezone.utc)},
            ]),
            ("FROM analysis_run_detectors", [
                {"run_id": 8, "name": "Detector A", "detector_version": "v1",
                 "description": "A.", "score": 78.0, "error": None, "source": "Built-in"},
                {"run_id": 8, "name": "Detector B", "detector_version": "v2",
                 "description": "B.", "score": 86.0, "error": None, "source": "Built-in"},
            ]),
            ("FROM analysis_run_segments", [
                {"run_id": 8, "segment_no": 1, "excerpt": "First part",
                 "score": 80.0, "detector_count": 2},
            ]),
            ("FROM submission_results", [
                {"submission_id": 202, "name": "Detector A", "description": "A.",
                 "score": 40.0, "error": None, "source": "Built-in"},
            ]),
        )
        built = reporting.build_assignment_submission_reports(2, 4, query_fn=db)
        self.assertEqual(len(built), 2)
        alice = built[0][1]
        bob = built[1][1]
        self.assertEqual(alice["header"]["scope"], "submission")
        self.assertEqual(alice["summary"]["score"], 82.0)
        self.assertEqual(alice["summary"]["runs"], 2)
        self.assertEqual(len(alice["breakdown"]["detectors"]), 2)
        self.assertEqual(len(alice["breakdown"]["segments"]), 1)
        self.assertEqual(bob["summary"]["score"], 40.0)
        self.assertEqual(len(bob["breakdown"]["detectors"]), 1)
        self.assertEqual(bob["breakdown"]["history"], [])
        # One pass: assignment context (5) + runs + detectors + segments + legacy results.
        self.assertEqual(len(db.calls), 9)


class SubmissionBuilderTests(unittest.TestCase):
    def test_build_submission_report_exposes_runs_detectors_segments_and_baseline(self):
        db = FakeDB(
            (
                "WHERE sub.id = %s AND a.teacher_id = %s",
                [{
                    "id": 44, "assignment_id": 2, "student_id": 1,
                    "assignment_title": "Analysis", "due_date": date(2026, 9, 8),
                    "assignment_created_at": datetime(2026, 8, 20, tzinfo=timezone.utc),
                    "student_name": "Alice Adams", "classroom_id": 9,
                    "classroom_name": "English 10", "status": "analyzed",
                    "submitted_at": datetime(2026, 9, 8, 10, 0, tzinfo=timezone.utc),
                    "analyzed_at": datetime(2026, 9, 9, 10, 0, tzinfo=timezone.utc),
                    "word_count": 320, "text_source": "manual", "has_text": True,
                    "overall_score": 80.0, "band": "high", "confidence": "moderate",
                    "run_version": 2, "run_score": 80.0, "run_spread": 8.0,
                    "run_confidence": "moderate", "run_agree": True,
                    "run_created_at": datetime(2026, 9, 9, 10, 0, tzinfo=timezone.utc),
                }],
            ),
            (
                "FROM analysis_runs WHERE submission_id = %s ORDER BY version DESC",
                [{
                    "id": 8, "version": 2, "overall_score": 80.0, "band": "high",
                    "confidence": "moderate", "spread": 8.0, "agree": True, "words": 320,
                    "created_at": datetime(2026, 9, 9, 10, 0, tzinfo=timezone.utc),
                }],
            ),
            (
                "FROM analysis_run_detectors WHERE run_id = %s",
                [
                    {"name": "Detector A", "detector_version": "v1", "description": "A.",
                     "score": 76.0, "error": None, "source": "Built-in"},
                    {"name": "Detector B", "detector_version": "v2", "description": "B.",
                     "score": 84.0, "error": None, "source": "Built-in"},
                ],
            ),
            (
                "FROM analysis_run_segments WHERE run_id = %s",
                [
                    {"segment_no": 1, "excerpt": "First part", "score": 70.0, "detector_count": 2},
                    {"segment_no": 2, "excerpt": "Second part", "score": 90.0, "detector_count": 2},
                ],
            ),
            (
                "a.teacher_id = %s AND sub.student_id = ANY(%s)",
                [{
                    "student_id": 1, "assignment_id": 1,
                    "due_date": date(2026, 9, 1),
                    "assignment_created_at": datetime(2026, 8, 20, tzinfo=timezone.utc),
                    "run_score": 40.0, "legacy_score": 40.0,
                }],
            ),
        )
        report = reporting.build_submission_report(44, 4, query_fn=db)
        self.assertIsNotNone(report)
        self.assertEqual(report["header"]["scope"], "submission")
        self.assertEqual(report["summary"]["score"], 80.0)
        self.assertEqual(report["summary"]["detectors"], 2)
        self.assertEqual(report["summary"]["segments"], 2)
        self.assertEqual(report["breakdown"]["overall"]["band"], "high")
        self.assertEqual(report["breakdown"]["baseline"]["earlier_average"], 40.0)
        self.assertEqual(report["breakdown"]["baseline"]["delta"], 40.0)
        self.assertTrue(report["breakdown"]["baseline"]["changed"])
        self.assertEqual(report["breakdown"]["history"][0]["version"], 2)
        self.assertTrue(report["breakdown"]["history"][0]["is_latest"])
        self.assertEqual(report["items"][1]["band_label"], "High signal")
        self.assertEqual(report["meta"]["run_versions"], {"44": 2})

    def test_submission_report_falls_back_to_legacy_columns_without_a_run(self):
        db = FakeDB(
            (
                "WHERE sub.id = %s AND a.teacher_id = %s",
                [{
                    "id": 44, "assignment_id": 2, "student_id": 1,
                    "assignment_title": "Analysis", "due_date": date(2026, 9, 8),
                    "assignment_created_at": datetime(2026, 8, 20, tzinfo=timezone.utc),
                    "student_name": "Alice Adams", "classroom_id": 9,
                    "classroom_name": "English 10", "status": "analyzed",
                    "submitted_at": None,
                    "analyzed_at": datetime(2026, 9, 9, 10, 0, tzinfo=timezone.utc),
                    "word_count": 200, "text_source": "manual", "has_text": True,
                    "overall_score": 55.0, "band": "mid", "confidence": "moderate",
                    "run_version": None, "run_score": None, "run_spread": None,
                    "run_confidence": None, "run_agree": None, "run_created_at": None,
                }],
            ),
            ("FROM analysis_runs WHERE submission_id = %s", []),
            (
                "FROM submission_results WHERE submission_id = %s",
                [{"name": "Detector A", "description": "A.", "score": 55.0,
                  "error": None, "source": "Built-in"}],
            ),
            ("a.teacher_id = %s AND sub.student_id = ANY(%s)", []),
        )
        report = reporting.build_submission_report(44, 4, query_fn=db)
        self.assertEqual(report["summary"]["score"], 55.0)
        self.assertEqual(report["breakdown"]["overall"]["band"], "mixed")
        self.assertEqual(report["summary"]["segments"], 0)
        self.assertIsNone(report["breakdown"]["baseline"]["earlier_average"])

    def test_excluded_submission_report_does_not_present_a_score_or_baseline(self):
        db = FakeDB(
            (
                "WHERE sub.id = %s AND a.teacher_id = %s",
                [{
                    "id": 44, "assignment_id": 2, "student_id": 1,
                    "assignment_title": "Analysis", "due_date": date(2026, 9, 8),
                    "assignment_created_at": datetime(2026, 8, 20, tzinfo=timezone.utc),
                    "student_name": "Alice Adams", "classroom_id": 9,
                    "classroom_name": "English 10", "status": "excluded",
                    "submitted_at": datetime(2026, 9, 8, 10, 0, tzinfo=timezone.utc),
                    "analyzed_at": datetime(2026, 9, 9, 10, 0, tzinfo=timezone.utc),
                    "word_count": 200, "text_source": "manual", "has_text": True,
                    "overall_score": 88.0, "band": "high", "confidence": "moderate",
                    "run_version": None, "run_score": None, "run_spread": None,
                    "run_confidence": None, "run_agree": None, "run_created_at": None,
                }],
            ),
            ("FROM analysis_runs WHERE submission_id = %s", []),
            (
                "FROM submission_results WHERE submission_id = %s",
                [{"name": "Detector A", "description": "A.", "score": 88.0,
                  "error": None, "source": "Built-in"}],
            ),
            (
                "a.teacher_id = %s AND sub.student_id = ANY(%s)",
                [{"student_id": 1, "assignment_id": 1, "due_date": date(2026, 9, 1),
                  "assignment_created_at": datetime(2026, 8, 20, tzinfo=timezone.utc),
                  "run_score": 40.0, "legacy_score": 40.0}],
            ),
        )
        report = reporting.build_submission_report(44, 4, query_fn=db)
        self.assertIsNone(report["summary"]["score"])
        self.assertTrue(report["breakdown"]["overall"]["excluded"])
        self.assertEqual(report["breakdown"]["overall"]["band"], "missing")
        self.assertIsNone(report["breakdown"]["baseline"]["earlier_average"])
        self.assertIsNone(report["breakdown"]["baseline"]["delta"])
        self.assertFalse(report["breakdown"]["baseline"]["changed"])
        # Detector detail stays available for reference.
        self.assertEqual(report["breakdown"]["detectors"][0]["score"], 88.0)


class RollupTests(unittest.TestCase):
    def test_store_and_get_rollup_round_trip_json(self):
        payload = {"header": {"title": "English 10"}, "items": [{"score": 1}]}
        db = FakeDB(("SELECT payload, rebuilt_at", [{"payload": json.dumps(payload), "rebuilt_at": None}]))
        rollups.store_rollup("class", 9, payload, query_fn=db)
        sql, params, fetch = db.calls[-1]
        self.assertIn("report_rollups", sql)
        self.assertEqual(params[0], "class")
        self.assertEqual(params[1], 9)
        self.assertFalse(fetch)
        self.assertEqual(rollups.get_rollup("class", 9, query_fn=db), payload)

    def test_rebuild_for_submission_uses_report_builders_and_refreshes_three_scopes(self):
        db = FakeDB(
            (
                "SELECT sub.student_id, sub.assignment_id, a.teacher_id",
                [{"student_id": 1, "assignment_id": 2, "teacher_id": 4}],
            ),
            (
                "SELECT classroom_id AS id FROM assignment_classrooms",
                [{"id": 9}, {"id": 10}],
            ),
        )
        stored = []
        with (
            patch.object(rollups.reporting, "build_student_report", return_value={"scope": "student"}),
            patch.object(rollups.reporting, "build_assignment_report", return_value={"scope": "assignment"}),
            patch.object(rollups.reporting, "build_class_report", return_value={"scope": "class"}),
            patch.object(rollups, "store_rollup", side_effect=lambda *args: stored.append(args)),
        ):
            counts = rollups.rebuild_for_submission(44, query_fn=db)
        self.assertEqual(counts, {"student": 1, "assignment": 1, "class": 2})
        self.assertEqual([(args[0], args[1]) for args in stored], [
            ("student", 1), ("assignment", 2), ("class", 9), ("class", 10),
        ])

    def test_rebuild_class_stores_the_exact_report_payload(self):
        payload = {"header": {"title": "English 10"}}
        db = FakeDB()
        with (
            patch.object(rollups.reporting, "build_class_report", return_value=payload) as builder,
            patch.object(rollups, "store_rollup") as store,
        ):
            result = rollups.rebuild_class(9, 4, query_fn=db)
        self.assertIs(result, payload)
        builder.assert_called_once_with(9, 4, query_fn=db, limit=1000)
        store.assert_called_once_with("class", 9, payload, db)

    def test_unknown_rollup_scope_is_rejected(self):
        with self.assertRaises(ValueError):
            rollups.store_rollup("teacher", 1, {}, query_fn=FakeDB())


class AnalysisRunTests(unittest.TestCase):
    def test_detector_versions_pin_models_and_custom_hosts(self):
        self.assertEqual(
            analysis_runs.detector_version({"name": "Perplexity (perplexity-based indicator)"}),
            "gpt2",
        )
        self.assertEqual(
            analysis_runs.detector_version({"name": "DistilBert classifier"}),
            "rasbt/ai-text-detector-distilbert",
        )
        self.assertEqual(
            analysis_runs.detector_version({"name": "School API", "source": "Your API: detector.example"}),
            "custom:detector.example",
        )

    def test_record_run_skips_child_rows_when_insert_returns_nothing(self):
        db = FakeDB()
        many = FakeDB()
        run_id = analysis_runs.record_run(
            44, {"average": 71.0, "confidence": "moderate", "spread": 5.0,
                 "agree": True, "words": 300},
            [{"name": "Detector A", "score": 71.0}],
            [{"segment_no": 1, "excerpt": "text", "score": 71.0, "detector_count": 1}],
            query_fn=db, execute_many_fn=many,
        )
        self.assertIsNone(run_id)
        self.assertEqual(len(db.ran("INSERT INTO analysis_runs")), 1)
        self.assertEqual(many.calls, [])

    def test_record_run_appends_version_and_child_rows(self):
        db = FakeDB(("INSERT INTO analysis_runs", [{"id": 8}]))
        many_calls = []

        def many(statements):
            many_calls.append(statements)

        segments = [{"segment_no": 1, "excerpt": "text", "score": 71.0, "detector_count": 1}]
        run_id = analysis_runs.record_run(
            44, {"average": 71.0, "confidence": "moderate", "spread": 5.0,
                 "agree": True, "words": 300},
            [{"name": "Detector A", "score": 71.0, "description": "A.", "source": "Built-in"}],
            segments, query_fn=db, execute_many_fn=many,
        )
        self.assertEqual(run_id, 8)
        insert_sql, params, _ = db.calls[0]
        self.assertIn("COALESCE(MAX(version), 0) + 1", insert_sql)
        self.assertEqual(params[1], 44)
        self.assertEqual(len(many_calls), 1)
        statements = many_calls[0]
        self.assertEqual(len(statements), 2)
        self.assertIn("analysis_run_detectors", statements[0][0])
        self.assertIn("analysis_run_segments", statements[1][0])

    def test_record_run_with_defaults_uses_one_transaction_and_locks_submission(self):
        db = FakeDB(("INSERT INTO analysis_runs", [{"id": 9}]))

        @contextmanager
        def session():
            yield db

        with patch.object(analysis_runs, "query_session", session):
            run_id = analysis_runs.record_run(
                44, {"average": 71.0, "confidence": "moderate", "spread": 5.0,
                     "agree": True, "words": 300},
                [{"name": "Detector A", "score": 71.0}],
                [{"segment_no": 1, "excerpt": "text", "score": 71.0, "detector_count": 1}],
            )
        self.assertEqual(run_id, 9)
        self.assertEqual(len(db.ran("FOR UPDATE")), 1)
        self.assertEqual(len(db.ran("INSERT INTO analysis_runs")), 1)
        self.assertEqual(len(db.ran("INSERT INTO analysis_run_detectors")), 1)
        self.assertEqual(len(db.ran("INSERT INTO analysis_run_segments")), 1)


class DetailedScoringTests(unittest.TestCase):
    def test_run_detectors_detailed_returns_one_segment_per_chunk(self):
        class Detector:
            name = "Fake"
            description = "Fake detector."

            def safe_analyze(self, text):
                return {"name": self.name, "description": self.description,
                        "score": 40.0 if "first" in text else 70.0, "error": None}

        text = ("first " * 500) + ("second " * 500)
        results, truncated, segments = scoring.run_detectors_detailed([Detector()], text)
        self.assertEqual(len(results), 1)
        self.assertFalse(truncated)
        self.assertGreaterEqual(len(segments), 2)
        self.assertEqual(segments[0]["segment_no"], 1)
        self.assertIsNotNone(segments[0]["score"])
        self.assertLessEqual(len(segments[0]["excerpt"]), 280)
        self.assertEqual(segments[0]["detector_count"], 1)


class RoutePermissionTests(unittest.TestCase):
    def setUp(self):
        self.client = project_app.app.test_client()

    def login(self, user_id=4):
        with self.client.session_transaction() as session:
            session["user_id"] = user_id

    def test_reports_require_login(self):
        for url in ("/reports", "/reports/class/1", "/api/reports/class/1",
                    "/api/reports/student/1", "/reports/export/class/1.zip"):
            response = self.client.get(url)
            if url.startswith("/api/"):
                self.assertEqual(response.status_code, 401, url)
            else:
                self.assertEqual(response.status_code, 302, url)
                self.assertTrue(response.headers["Location"].endswith("/login"), url)

    def test_unknown_scope_is_a_404_for_logged_in_teachers(self):
        self.login()
        with patch.object(reports, "query", FakeDB()):
            response = self.client.get("/api/reports/teacher/1")
        self.assertEqual(response.status_code, 404)

    def test_missing_or_foreign_reports_are_a_404(self):
        self.login()
        with patch.object(reports, "_build", return_value=None):
            for scope in ("class", "assignment", "student", "submission"):
                self.assertEqual(
                    self.client.get(f"/api/reports/{scope}/99").status_code, 404, scope,
                )

    def test_build_forwards_teacher_and_window_to_the_class_builder(self):
        payload = {"header": {"title": "English 10"}}
        db = FakeDB()
        with patch.object(reports.reporting, "build_class_report", return_value=payload) as builder:
            result = reports._build("class", 9, 4, offset=5, limit=25, query_fn=db)
        self.assertIs(result, payload)
        builder.assert_called_once_with(9, 4, query_fn=db, offset=5, limit=25)

    def test_api_returns_the_one_envelope(self):
        payload = {
            "header": {"title": "English 10", "scope": "class", "context": {}},
            "summary": {"students": 0},
            "breakdown": {"assignments": []},
            "items": [],
            "meta": {"generated_at": "2026-12-14T12:00:00+00:00"},
        }
        self.login()
        with patch.object(reports, "_build", return_value=payload) as builder:
            response = self.client.get("/api/reports/class/9?offset=5&limit=25")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), payload)
        builder.assert_called_once_with("class", 9, 4, offset=5, limit=25)


class SnapshotAndExportTests(unittest.TestCase):
    def test_create_snapshot_stores_the_frozen_envelope_with_a_token(self):
        db = FakeDB((
            "INSERT INTO report_snapshots",
            [{"id": 6, "share_token": "frozen-token", "created_at": date(2026, 12, 14)}],
        ))
        payload = {"header": {"title": "English 10"}}
        with patch.object(reports, "query", db):
            created = reports._create_snapshot(4, "class", 9, payload)
        self.assertEqual(created["token"], "frozen-token")
        sql, params, _ = db.calls[0]
        self.assertIn("payload", sql)
        self.assertEqual(params[0], 4)
        self.assertEqual(params[1], "class")
        self.assertEqual(params[2], 9)
        self.assertEqual(params[3], "English 10")
        self.assertEqual(json.loads(params[4]), payload)

    def test_zip_export_contains_one_print_ready_file_per_entry(self):
        entries = [
            ("alice-1.html", "student", 1, {"header": {"title": "Alice"}}),
            ("bob-2.html", "student", 2, {"header": {"title": "Bob"}}),
        ]
        created = [
            {"id": 1, "token": "t1", "created_at": None},
            {"id": 2, "token": "t2", "created_at": None},
        ]
        with (
            patch.object(reports, "_create_snapshots", return_value=created) as snapshots,
            patch.object(reports, "render_template", return_value="<html>frozen</html>") as render,
        ):
            archive = reports._zip_reports(4, entries)
        with zipfile.ZipFile(archive) as zipped:
            self.assertEqual(sorted(zipped.namelist()), ["alice-1.html", "bob-2.html"])
            self.assertEqual(zipped.read("alice-1.html").decode(), "<html>frozen</html>")
        snapshots.assert_called_once_with(4, entries)
        self.assertEqual(render.call_count, 2)
        self.assertEqual(render.call_args.kwargs["report"], entries[1][3])

    def test_snapshot_lookup_enforces_expiry_in_sql(self):
        payload = {
            "header": {"title": "English 10", "scope": "class", "context": {}},
            "summary": {}, "breakdown": {}, "items": [], "meta": {},
        }
        db = FakeDB(("report_snapshots", [{
            "id": 1, "scope": "class", "scope_id": 9, "title": "English 10",
            "payload": payload, "share_token": "token",
            "created_at": datetime.now(timezone.utc),
        }]))
        with (
            patch.object(reports, "query", db),
            patch.object(reports, "render_template", return_value="ok"),
        ):
            response = project_app.app.test_client().get("/reports/snapshot/token")
        self.assertEqual(response.status_code, 200)
        sql, params, _ = db.calls[0]
        self.assertIn("created_at > now()", sql)
        self.assertEqual(params, ("token", 30))

    def test_create_snapshots_inserts_all_rows_once(self):
        entries = [
            ("a.html", "student", 1, {"header": {"title": "Alice"}}),
            ("b.html", "student", 2, {"header": {"title": "Bob"}}),
        ]
        db = FakeDB((
            "INSERT INTO report_snapshots",
            lambda params: [
                {"id": 11, "share_token": params[11], "created_at": date(2026, 12, 14)},
                {"id": 10, "share_token": params[5], "created_at": date(2026, 12, 14)},
            ],
        ))
        with patch.object(reports, "query", db):
            created = reports._create_snapshots(4, entries)
        self.assertEqual(len(db.calls), 1)
        sql, params, _ = db.calls[0]
        self.assertEqual(sql.count("%s"), 12)
        self.assertEqual(len(params), 12)
        # Rows are matched back by token, not by the order the database returned them.
        self.assertEqual(created[0]["id"], 10)
        self.assertEqual(created[1]["id"], 11)
        self.assertEqual(created[0]["token"], params[5])
        self.assertEqual(created[1]["token"], params[11])

    def test_slug_is_safe_for_download_names(self):
        self.assertEqual(reports._slug("Zoë O'Connor!"), "zo-o-connor")
        self.assertEqual(reports._slug("", "report"), "report")


class ClassStripTests(unittest.TestCase):
    def test_build_class_strips_scores_band_paths_and_flags(self):
        report = {
            "breakdown": {"assignments": [
                {"title": "Essay 1"}, {"title": "Essay 2"},
                {"title": "Essay 3"}, {"title": "Essay 4"},
            ]},
            "items": [{
                "id": 7, "name": "Alice Adams", "average": 60.0, "changed_count": 1,
                "needs_attention": True,
                "cells": [
                    {"assignment_title": "Essay 1", "score": 80.0, "band": "high"},
                    {"assignment_title": "Essay 2", "score": None, "band": "missing"},
                    {"assignment_title": "Essay 3", "score": 40.0, "band": "low",
                     "changed": True, "disagree": True},
                    {"assignment_title": "Essay 4", "score": 60.0, "band": "mixed"},
                ],
            }],
        }
        strip = reports.build_class_strips(report)[0]
        self.assertEqual(strip["id"], 7)
        self.assertEqual(strip["name"], "Alice Adams")
        self.assertEqual((strip["usual_low"], strip["usual_high"]), (40.0, 80.0))
        self.assertEqual([m["number"] for m in strip["markers"]], [1, 3, 4])
        self.assertTrue(strip["markers"][1]["changed"])
        self.assertTrue(strip["markers"][1]["disagree"])
        self.assertEqual(strip["latest"]["score"], 60)
        self.assertEqual(len(strip["paths"]), 1)
        band = strip["band"]
        self.assertLessEqual(band["x"], strip["markers"][1]["x"])
        self.assertGreaterEqual(band["x"] + band["width"], strip["markers"][0]["x"])
        self.assertGreater(strip["height"], strip["axis_label_y"])

    def test_build_class_strips_handles_no_scores_or_single_score(self):
        empty = {"items": [{"id": 1, "name": "Ben", "cells": [
            {"assignment_title": "Essay", "score": None, "band": "missing"},
        ]}]}
        strip = reports.build_class_strips(empty)[0]
        self.assertIsNone(strip["band"])
        self.assertIsNone(strip["latest"])
        self.assertEqual(strip["markers"], [])
        first = {"items": [{"id": 2, "name": "Cy", "cells": [
            {"assignment_title": "Essay", "score": 50.0, "band": "mixed"},
        ]}]}
        strip = reports.build_class_strips(first)[0]
        self.assertIsNone(strip["band"])
        self.assertEqual(strip["latest"]["score"], 50)
        self.assertEqual(strip["paths"], [])


class FrozenTemplateTests(unittest.TestCase):
    def render(self, **context):
        with project_app.app.test_request_context("/reports/snapshot/token"):
            return project_app.app.jinja_env.get_template("report_frozen.html").render(**context)

    def test_frozen_class_report_shows_grid_bands_and_disclaimer(self):
        payload = {
            "header": {"title": "English 10", "scope": "class",
                       "context": {"student_count": 1, "assignment_count": 1,
                                   "school_year": "2026-2027"}},
            "summary": {"students": 1, "assignments": 1, "analyzed": 1,
                        "missing": 0, "high": 1, "mixed": 0, "low": 0,
                        "average": 82.0, "changed": 0, "needs_attention": 1},
            "breakdown": {
                "distribution": {"low": 0, "mixed": 0, "high": 1, "missing": 0},
                "assignments": [{"id": 1, "title": "Essay", "due_date": "2026-09-01"}],
                "needs_attention": [{"student_name": "Alice Adams", "assignment_title": "Essay",
                                     "score": 82.0, "band": "high", "reason": "High signal"}],
            },
            "items": [{
                "id": 1, "name": "Alice Adams", "average": 82.0,
                "cells": [{"assignment_id": 1, "band": "high", "score": 82.0,
                           "band_label": "High signal", "disagree": False,
                           "changed": False, "delta": None}],
            }],
            "meta": {"generated_at": "2026-12-14T12:00:00+00:00",
                     "disclaimer": reporting.DISCLAIMER, "run_versions": {"44": 1}},
        }
        html = self.render(report=payload, snapshot={"id": 1, "created_at": "now"},
                           shared=True, print_view=False)
        self.assertIn("English 10", html)
        self.assertIn("Alice Adams", html)
        self.assertIn("High signal", html)
        self.assertIn("82", html)
        self.assertIn("not proof", html.lower())
        self.assertIn("Frozen report", html)
        self.assertIn("window.print()", html)


if __name__ == "__main__":
    unittest.main()
