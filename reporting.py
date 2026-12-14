"""Build the one report envelope used by every scope.

The atom is a submission. A class report is the grid of submissions, an
assignment report is one column, a student report is one row and a submission
report is one cell. Every builder returns the same envelope:

    header / summary / breakdown / items / meta

Bands here are the report bands: Low (<30), Mixed (30-60), High signal (>60),
Missing. The legacy detector pages keep scoring.py's 35/65 bands.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

from helpers import query

LOW_MAX = 30
HIGH_MIN = 60
CHANGE_THRESHOLD = 15      # points away from the student's own earlier average
DISAGREE_SPREAD = 30       # detectors further apart than this visibly disagree

BAND_META = {
    "low": {"label": "Low", "symbol": "\u25cb", "hint": "under 30"},
    "mixed": {"label": "Mixed", "symbol": "\u25d0", "hint": "30 to 60"},
    "high": {"label": "High signal", "symbol": "\u25b2", "hint": "over 60"},
    "missing": {"label": "Missing", "symbol": "\u2013", "hint": "no score yet"},
}
BAND_LABELS = {key: value["label"] for key, value in BAND_META.items()}

DISCLAIMER = (
    "These scores are AI-signal indicators, not proof. Detectors make mistakes, "
    "especially on short text and writing by non-native English speakers. Compare "
    "each student with their own earlier work and talk with them before deciding anything."
)

_LATEST_RUN = """
    LEFT JOIN LATERAL (
        SELECT ar.id AS run_id, ar.version AS run_version, ar.overall_score AS run_score,
               ar.spread AS run_spread, ar.confidence AS run_confidence,
               ar.agree AS run_agree, ar.created_at AS run_created_at
        FROM analysis_runs ar
        WHERE ar.submission_id = sub.id
        ORDER BY ar.version DESC
        LIMIT 1
    ) r ON TRUE
"""


# ---------- small helpers ----------

def report_band(score):
    """Report band for a 0-100 score. None means missing."""
    if isinstance(score, bool) or not isinstance(score, (int, float, Decimal)):
        return "missing"
    value = float(score)
    if value < LOW_MAX:
        return "low"
    if value <= HIGH_MIN:
        return "mixed"
    return "high"


def band_label(band):
    return BAND_LABELS.get(band, "Missing")


def _number(value):
    if value is None:
        return None
    try:
        return round(float(value), 1)
    except (TypeError, ValueError):
        return None


def _iso(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return None


def _assignment_date(assignment):
    value = assignment.get("due_date") or assignment.get("assignment_created_at")
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.max


def _assignment_key(assignment):
    return (_assignment_date(assignment), assignment.get("id") or 0)


def _mean(values):
    values = [value for value in values if value is not None]
    return round(sum(values) / len(values), 1) if values else None


def _distribution(cells):
    counts = {"low": 0, "mixed": 0, "high": 0, "missing": 0}
    for cell in cells:
        if cell.get("status") == "excluded":
            continue
        counts[cell.get("band") if cell.get("band") in counts else "missing"] += 1
    return counts


def _generated_at(value=None):
    return (value or datetime.now(timezone.utc)).isoformat(timespec="seconds")


def _meta(scope, run_versions=None, window=None, generated_at=None, **extra):
    meta = {
        "scope": scope,
        "generated_at": _generated_at(generated_at),
        "report_version": 1,
        "bands": {
            "low_max": LOW_MAX,
            "high_min": HIGH_MIN,
            "labels": BAND_LABELS,
            "symbols": {key: value["symbol"] for key, value in BAND_META.items()},
        },
        "run_versions": {str(key): value for key, value in (run_versions or {}).items()},
        "disclaimer": DISCLAIMER,
    }
    if window:
        meta["window"] = window
    meta.update(extra)
    return meta


def _summary_value(value):
    return value if value is not None else 0


# ---------- submission cells ----------

def _cell(assignment, row):
    """One grid cell from a submission row (or None when no row exists)."""
    cell = {
        "assignment_id": assignment["id"],
        "assignment_title": assignment.get("title") or "",
        "due_date": _iso(assignment.get("due_date")),
        "submission_id": None,
        "student_id": None,
        "student_name": None,
        "status": "missing",
        "status_label": "Missing",
        "score": None,
        "band": "missing",
        "band_label": "Missing",
        "date": None,
        "run_version": None,
        "spread": None,
        "disagree": False,
        "baseline": None,
        "delta": None,
        "changed": False,
        "missing": True,
        "needs_attention": False,
    }
    if row is None:
        return cell

    score = _number(row.get("run_score"))
    if score is None:
        score = _number(row.get("legacy_score"))
    spread = _number(row.get("run_spread"))
    workflow = row.get("workflow_status") or "pending"
    if workflow == "excluded":
        # Excluded work is outside the report. Never let a stored score or
        # spread affect averages, baselines, flags or the band distribution.
        score = None
        spread = None
    due_date = assignment.get("due_date")
    submitted = row.get("submitted_at") or row.get("analyzed_at") or row.get("submission_created_at")
    late = bool(due_date and submitted and _iso(submitted) and _iso(submitted) > _iso(due_date))

    if workflow == "excluded":
        status, status_label = "excluded", "Excluded"
    elif score is not None:
        status, status_label = ("late" if late else "submitted"), ("Late" if late else "Submitted")
    elif workflow == "failed":
        status, status_label = "failed", "Analysis failed"
    elif workflow in ("captured", "review"):
        status, status_label = "pending", "Not analyzed"
    else:
        status, status_label = "missing", "Missing"

    band = report_band(score)
    disagree = spread is not None and spread > DISAGREE_SPREAD
    cell.update({
        "submission_id": row.get("submission_id"),
        "student_id": row.get("student_id"),
        "student_name": row.get("student_name"),
        "status": status,
        "status_label": status_label,
        "score": score,
        "band": band,
        "band_label": band_label(band),
        "date": _iso(submitted),
        "run_version": row.get("run_version"),
        "spread": spread,
        "disagree": disagree,
        "missing": score is None and status != "excluded",
        "needs_attention": band == "high" or disagree,
    })
    return cell


def _with_baseline(cells):
    """Fill baseline/delta/changed using only the student's earlier scored work."""
    earlier = []
    for cell in cells:
        if earlier:
            baseline = _mean(earlier)
            cell["baseline"] = baseline
            if cell.get("score") is not None:
                delta = round(cell["score"] - baseline, 1)
                cell["delta"] = delta
                cell["changed"] = abs(delta) >= CHANGE_THRESHOLD
        if cell.get("score") is not None:
            earlier.append(cell["score"])
    return cells


def _row_lookup(rows):
    return {(row["student_id"], row["assignment_id"]): row for row in rows}


# ---------- class ----------

def _classroom_assignments(q, classroom_id, teacher_id):
    return q(
        """
        SELECT a.id, a.title, a.due_date, a.created_at AS assignment_created_at
        FROM assignments a
        WHERE a.teacher_id = %s
          AND (
              EXISTS (SELECT 1 FROM assignment_classrooms ac
                      WHERE ac.assignment_id = a.id AND ac.classroom_id = %s)
              OR a.classroom_id = %s
          )
        ORDER BY COALESCE(a.due_date, a.created_at::date), a.id
        """,
        (teacher_id, classroom_id, classroom_id),
    )


def _class_rows(q, classroom_id, teacher_id):
    return q(
        f"""
        SELECT sub.id AS submission_id, sub.assignment_id, sub.student_id,
               sub.status AS workflow_status, sub.submitted_at, sub.analyzed_at,
               sub.created_at AS submission_created_at,
               (sub.ocr_text IS NOT NULL AND btrim(sub.ocr_text) <> '') AS has_text,
               st.name AS student_name,
               r.run_version, r.run_score, r.run_spread, r.run_confidence,
               r.run_agree, r.run_created_at,
               sub.overall_score AS legacy_score, sub.band AS legacy_band,
               sub.confidence AS legacy_confidence
        FROM submissions sub
        JOIN assignments a ON a.id = sub.assignment_id
        JOIN students st ON st.id = sub.student_id
        {_LATEST_RUN}
        WHERE a.teacher_id = %s AND st.classroom_id = %s
          AND (
              EXISTS (SELECT 1 FROM assignment_classrooms ac
                      WHERE ac.assignment_id = a.id AND ac.classroom_id = %s)
              OR a.classroom_id = %s
          )
        """,
        (teacher_id, classroom_id, classroom_id, classroom_id),
    )


def assemble_class_report(classroom, assignments, students, rows,
                          offset=0, limit=500, generated_at=None):
    lookup = _row_lookup(rows)
    items, all_cells, run_versions = [], [], {}
    for student in students:
        cells = _with_baseline([
            _cell(assignment, lookup.get((student["id"], assignment["id"])))
            for assignment in assignments
        ])
        for cell in cells:
            if cell.get("student_id") is None:
                cell["student_id"] = student["id"]
                cell["student_name"] = student["name"]
            if cell.get("run_version") and cell.get("submission_id"):
                run_versions[cell["submission_id"]] = cell["run_version"]
        scored = [cell["score"] for cell in cells if cell["score"] is not None]
        items.append({
            "scope": "student",
            "id": student["id"],
            "name": student["name"],
            "average": _mean(scored),
            "max_score": max(scored) if scored else None,
            "baseline": _mean(scored),
            "missing_count": sum(1 for cell in cells if cell["missing"]),
            "changed_count": sum(1 for cell in cells if cell["changed"]),
            "needs_attention": any(cell["needs_attention"] for cell in cells),
            "cells": cells,
        })
        all_cells.extend(cells)

    distribution = _distribution(all_cells)
    scored_values = [cell["score"] for cell in all_cells if cell["score"] is not None]
    total_students = len(students)
    offset = max(0, int(offset or 0))
    limit = max(1, int(limit or 500))
    window_items = items[offset:offset + limit]
    window_versions = {
        submission_id: version
        for student in window_items
        for submission_id, version in (
            (cell["submission_id"], cell["run_version"]) for cell in student["cells"]
        )
        if submission_id and version
    }

    needs_attention = [
        {
            "student_id": cell["student_id"],
            "student_name": cell["student_name"],
            "assignment_id": cell["assignment_id"],
            "assignment_title": cell["assignment_title"],
            "submission_id": cell["submission_id"],
            "score": cell["score"],
            "band": cell["band"],
            "band_label": cell["band_label"],
            "reason": "Detectors disagree" if cell["disagree"] else "High signal",
        }
        for cell in all_cells
        if cell["needs_attention"] and cell["status"] != "excluded"
    ]
    needs_attention.sort(key=lambda item: (-(item["score"] or 0), item["student_name"] or ""))

    assignment_rows = []
    for assignment in assignments:
        cells = [cell for cell in all_cells if cell["assignment_id"] == assignment["id"]]
        values = [cell["score"] for cell in cells if cell["score"] is not None]
        assignment_rows.append({
            "id": assignment["id"],
            "title": assignment["title"],
            "due_date": _iso(assignment.get("due_date")),
            "average": _mean(values),
            "distribution": _distribution(cells),
            "missing": sum(1 for cell in cells if cell["missing"]),
            "needs_attention": sum(1 for cell in cells if cell["needs_attention"]),
        })

    summary = {
        "students": total_students,
        "assignments": len(assignments),
        "analyzed": len(scored_values),
        "missing": distribution["missing"],
        "high": distribution["high"],
        "mixed": distribution["mixed"],
        "low": distribution["low"],
        "average": _mean(scored_values),
        "changed": sum(1 for cell in all_cells if cell["changed"]),
        "needs_attention": len(needs_attention),
    }
    return {
        "header": {
            "title": classroom["name"],
            "scope": "class",
            "context": {
                "classroom_id": classroom["id"],
                "school_year": classroom.get("school_year"),
                "student_count": total_students,
                "assignment_count": len(assignments),
            },
        },
        "summary": summary,
        "breakdown": {
            "distribution": distribution,
            "assignments": assignment_rows,
            "needs_attention": needs_attention[:25],
            "bands": BAND_META,
            "disclaimer": DISCLAIMER,
        },
        "items": window_items,
        "meta": _meta(
            "class", window_versions,
            window={
                "offset": offset,
                "limit": limit,
                "total": total_students,
                "returned": len(window_items),
            },
            generated_at=generated_at,
            classroom_id=classroom["id"],
        ),
    }


def _class_data(q, classroom_id, teacher_id):
    """Load one class once; shared by the class grid and batch student exports."""
    rooms = q(
        "SELECT id, name, school_year FROM classrooms WHERE id = %s AND teacher_id = %s",
        (classroom_id, teacher_id),
    )
    if not rooms:
        return None
    classroom = rooms[0]
    assignments = _classroom_assignments(q, classroom_id, teacher_id)
    students = q(
        "SELECT id, name FROM students WHERE classroom_id = %s ORDER BY name, id",
        (classroom_id,),
    )
    rows = _class_rows(q, classroom_id, teacher_id)
    return classroom, assignments, students, rows


def build_class_report(classroom_id, teacher_id, query_fn=None,
                       offset=0, limit=500, generated_at=None):
    q = query_fn or query
    data = _class_data(q, classroom_id, teacher_id)
    if data is None:
        return None
    classroom, assignments, students, rows = data
    return assemble_class_report(
        classroom, assignments, students, rows,
        offset=offset, limit=limit, generated_at=generated_at,
    )


def build_class_student_reports(classroom_id, teacher_id, query_fn=None,
                                generated_at=None):
    """Every student's report envelope built from one pass over the class.

    Used by the class ZIP export so a 25-student class costs four queries
    instead of three queries per student.
    """
    q = query_fn or query
    data = _class_data(q, classroom_id, teacher_id)
    if data is None:
        return None
    classroom, assignments, students, rows = data
    lookup = _row_lookup(rows)
    results = []
    for student in students:
        cells = _with_baseline([
            _cell(assignment, lookup.get((student["id"], assignment["id"])))
            for assignment in assignments
        ])
        results.append((
            student,
            _student_envelope(student, classroom, cells, generated_at=generated_at),
        ))
    return results


# ---------- student ----------

def _student_rows(q, student_id, teacher_id):
    return q(
        f"""
        SELECT sub.id AS submission_id, sub.assignment_id, sub.student_id,
               sub.status AS workflow_status, sub.submitted_at, sub.analyzed_at,
               sub.created_at AS submission_created_at,
               (sub.ocr_text IS NOT NULL AND btrim(sub.ocr_text) <> '') AS has_text,
               st.name AS student_name,
               r.run_version, r.run_score, r.run_spread, r.run_confidence,
               r.run_agree, r.run_created_at,
               sub.overall_score AS legacy_score, sub.band AS legacy_band,
               sub.confidence AS legacy_confidence
        FROM submissions sub
        JOIN assignments a ON a.id = sub.assignment_id
        JOIN students st ON st.id = sub.student_id
        {_LATEST_RUN}
        WHERE a.teacher_id = %s AND sub.student_id = %s
        """,
        (teacher_id, student_id),
    )


def assemble_student_report(student, classroom, assignments, rows, generated_at=None):
    by_assignment = {row["assignment_id"]: row for row in rows}
    cells = _with_baseline([
        _cell(assignment, by_assignment.get(assignment["id"]))
        for assignment in assignments
    ])
    return _student_envelope(student, classroom, cells, generated_at=generated_at)


def _student_envelope(student, classroom, cells, generated_at=None):
    for cell in cells:
        if cell.get("student_id") is None:
            cell["student_id"] = student["id"]
            cell["student_name"] = student["name"]
    scored = [cell for cell in cells if cell["score"] is not None]
    distribution = _distribution(cells)
    trend = [
        {
            "assignment_id": cell["assignment_id"],
            "title": cell["assignment_title"],
            "score": cell["score"],
            "band": cell["band"],
            "date": cell["date"],
        }
        for cell in scored
    ]
    earlier = [cell["score"] for cell in scored[:-1]]
    earlier_average = _mean(earlier)
    latest = scored[-1] if scored else None
    delta = (
        round(latest["score"] - earlier_average, 1)
        if latest is not None and earlier_average is not None else None
    )
    run_versions = {
        cell["submission_id"]: cell["run_version"]
        for cell in cells if cell["submission_id"] and cell["run_version"]
    }
    summary = {
        "assignments": len(cells),
        "analyzed": len(scored),
        "missing": distribution["missing"],
        "high": distribution["high"],
        "mixed": distribution["mixed"],
        "low": distribution["low"],
        "average": _mean([cell["score"] for cell in scored]),
        "changed": sum(1 for cell in cells if cell["changed"]),
    }
    return {
        "header": {
            "title": student["name"],
            "scope": "student",
            "context": {
                "student_id": student["id"],
                "classroom_id": classroom["id"],
                "classroom_name": classroom["name"],
            },
        },
        "summary": summary,
        "breakdown": {
            "student": {"id": student["id"], "name": student["name"]},
            "classroom": {"id": classroom["id"], "name": classroom["name"]},
            "distribution": distribution,
            "trend": trend,
            "baseline_change": {
                "earlier_average": earlier_average,
                "latest_score": latest["score"] if latest else None,
                "latest_title": latest["assignment_title"] if latest else None,
                "delta": delta,
                "changed": delta is not None and abs(delta) >= CHANGE_THRESHOLD,
            },
            "bands": BAND_META,
            "disclaimer": DISCLAIMER,
        },
        "items": cells,
        "meta": _meta(
            "student", run_versions, generated_at=generated_at,
            student_id=student["id"], classroom_id=classroom["id"],
        ),
    }


def build_student_report(student_id, teacher_id, query_fn=None, generated_at=None):
    q = query_fn or query
    rows = q(
        """
        SELECT st.id, st.name, st.classroom_id, c.name AS classroom_name
        FROM students st JOIN classrooms c ON c.id = st.classroom_id
        WHERE st.id = %s AND c.teacher_id = %s
        """,
        (student_id, teacher_id),
    )
    if not rows:
        return None
    student = rows[0]
    classroom = {"id": student["classroom_id"], "name": student["classroom_name"]}
    assignments = _classroom_assignments(q, classroom["id"], teacher_id)
    submissions = _student_rows(q, student_id, teacher_id)
    return assemble_student_report(
        student, classroom, assignments, submissions, generated_at=generated_at,
    )


# ---------- assignment ----------

def _baseline_map(q, teacher_id, student_ids, target_assignment):
    if not student_ids:
        return {}
    history = q(
        f"""
        SELECT sub.student_id, sub.assignment_id, a.due_date,
               a.created_at AS assignment_created_at,
               r.run_score, sub.overall_score AS legacy_score
        FROM submissions sub
        JOIN assignments a ON a.id = sub.assignment_id
        {_LATEST_RUN}
        WHERE a.teacher_id = %s AND sub.student_id = ANY(%s)
          AND sub.status <> 'excluded'
        """,
        (teacher_id, list(student_ids)),
    )
    target_key = _assignment_key(target_assignment)
    per_student = {}
    for row in history:
        row_key = (_assignment_date(row), row.get("assignment_id") or 0)
        if row_key >= target_key:
            continue
        score = _number(row.get("run_score"))
        if score is None:
            score = _number(row.get("legacy_score"))
        if score is not None:
            per_student.setdefault(row["student_id"], []).append(score)
    return {student_id: _mean(scores) for student_id, scores in per_student.items()}


def _assignment_rows(q, assignment_id, classroom_ids):
    if not classroom_ids:
        return []
    return q(
        f"""
        SELECT sub.id AS submission_id, sub.assignment_id, sub.student_id,
               sub.status, sub.status AS workflow_status, sub.submitted_at, sub.analyzed_at,
               sub.created_at AS submission_created_at, sub.word_count, sub.text_source,
               (sub.ocr_text IS NOT NULL AND btrim(sub.ocr_text) <> '') AS has_text,
               st.name AS student_name, st.classroom_id, c.name AS classroom_name,
               r.run_version, r.run_score, r.run_spread, r.run_confidence,
               r.run_agree, r.run_created_at,
               sub.overall_score AS legacy_score, sub.band AS legacy_band,
               sub.confidence, sub.confidence AS legacy_confidence
        FROM submissions sub
        JOIN assignments a ON a.id = sub.assignment_id
        JOIN students st ON st.id = sub.student_id
        JOIN classrooms c ON c.id = st.classroom_id
        {_LATEST_RUN}
        WHERE sub.assignment_id = %s AND st.classroom_id = ANY(%s)
        ORDER BY st.name, st.id
        """,
        (assignment_id, list(classroom_ids)),
    )


def assemble_assignment_report(assignment, classrooms, students, rows,
                               baselines=None, generated_at=None):
    baselines = baselines or {}
    by_student = {row["student_id"]: row for row in rows}
    cells = []
    for student in students:
        cell = _cell(assignment, by_student.get(student["id"]))
        if cell["student_id"] is None:
            cell["student_id"] = student["id"]
            cell["student_name"] = student["name"]
        baseline = baselines.get(student["id"])
        if baseline is not None:
            cell["baseline"] = baseline
            if cell["score"] is not None:
                cell["delta"] = round(cell["score"] - baseline, 1)
                cell["changed"] = abs(cell["delta"]) >= CHANGE_THRESHOLD
        cells.append(cell)

    distribution = _distribution(cells)
    scored_values = [cell["score"] for cell in cells if cell["score"] is not None]
    outliers = [
        {
            "student_id": cell["student_id"], "student_name": cell["student_name"],
            "submission_id": cell["submission_id"], "score": cell["score"],
            "band": cell["band"], "band_label": cell["band_label"],
        }
        for cell in cells if cell["band"] == "high"
    ]
    outliers.sort(key=lambda item: -(item["score"] or 0))
    missing = [
        {
            "student_id": cell["student_id"], "student_name": cell["student_name"],
            "submission_id": cell["submission_id"], "status": cell["status"],
            "status_label": cell["status_label"],
        }
        for cell in cells if cell["missing"]
    ]
    disagreeing = [cell for cell in cells if cell["disagree"]]
    run_versions = {
        cell["submission_id"]: cell["run_version"]
        for cell in cells if cell["submission_id"] and cell["run_version"]
    }
    summary = {
        "students": len(students),
        "analyzed": len(scored_values),
        "missing": distribution["missing"],
        "high": distribution["high"],
        "mixed": distribution["mixed"],
        "low": distribution["low"],
        "average": _mean(scored_values),
        "needs_attention": sum(1 for cell in cells if cell["needs_attention"]),
        "changed": sum(1 for cell in cells if cell["changed"]),
    }
    return {
        "header": {
            "title": assignment["title"],
            "scope": "assignment",
            "context": {
                "assignment_id": assignment["id"],
                "due_date": _iso(assignment.get("due_date")),
                "classrooms": [{"id": room["id"], "name": room["name"]} for room in classrooms],
            },
        },
        "summary": summary,
        "breakdown": {
            "assignment": {
                "id": assignment["id"],
                "title": assignment["title"],
                "due_date": _iso(assignment.get("due_date")),
            },
            "distribution": distribution,
            "average": _mean(scored_values),
            "outliers": outliers,
            "missing": missing,
            "disagreeing": [
                {
                    "student_id": cell["student_id"], "student_name": cell["student_name"],
                    "submission_id": cell["submission_id"], "spread": cell["spread"],
                }
                for cell in disagreeing
            ],
            "bands": BAND_META,
            "disclaimer": DISCLAIMER,
        },
        "items": cells,
        "meta": _meta(
            "assignment", run_versions, generated_at=generated_at,
            assignment_id=assignment["id"],
        ),
    }


def _assignment_context(q, assignment_id, teacher_id):
    rows = q(
        """
        SELECT id, title, due_date, classroom_id, created_at AS assignment_created_at
        FROM assignments WHERE id = %s AND teacher_id = %s
        """,
        (assignment_id, teacher_id),
    )
    if not rows:
        return None
    assignment = rows[0]
    classrooms = q(
        """
        SELECT c.id, c.name
        FROM classrooms c
        WHERE c.teacher_id = %s
          AND (
              c.id = %s
              OR EXISTS (SELECT 1 FROM assignment_classrooms ac
                         WHERE ac.assignment_id = %s AND ac.classroom_id = c.id)
          )
        ORDER BY c.name, c.id
        """,
        (teacher_id, assignment.get("classroom_id"), assignment_id),
    )
    classroom_ids = [room["id"] for room in classrooms]
    students = q(
        """
        SELECT st.id, st.name, st.classroom_id, c.name AS classroom_name
        FROM students st JOIN classrooms c ON c.id = st.classroom_id
        WHERE c.teacher_id = %s AND st.classroom_id = ANY(%s)
        ORDER BY st.name, st.id
        """,
        (teacher_id, classroom_ids),
    )
    rows = _assignment_rows(q, assignment_id, classroom_ids)
    baselines = _baseline_map(q, teacher_id, [student["id"] for student in students], assignment)
    return assignment, classrooms, students, rows, baselines


def build_assignment_report(assignment_id, teacher_id, query_fn=None, generated_at=None):
    q = query_fn or query
    data = _assignment_context(q, assignment_id, teacher_id)
    if data is None:
        return None
    assignment, classrooms, students, rows, baselines = data
    return assemble_assignment_report(
        assignment, classrooms, students, rows, baselines, generated_at=generated_at,
    )


def _group_by(rows, key):
    grouped = {}
    for row in rows:
        grouped.setdefault(row[key], []).append(row)
    return grouped


def build_assignment_submission_reports(assignment_id, teacher_id, query_fn=None,
                                        generated_at=None):
    """One submission envelope per submission in an assignment.

    The assignment ZIP needs a detailed report per student, but doing four
    queries per student makes a 25-student export take half a minute. This
    fetches runs, detectors and segments for the whole assignment in bulk.
    """
    q = query_fn or query
    data = _assignment_context(q, assignment_id, teacher_id)
    if data is None:
        return None
    assignment, classrooms, students, rows, baselines = data
    if not rows:
        return []

    submission_ids = [row["submission_id"] for row in rows]
    runs = q(
        """
        SELECT id, submission_id, version, overall_score, band, confidence,
               spread, agree, words, created_at
        FROM analysis_runs
        WHERE submission_id = ANY(%s)
        ORDER BY submission_id, version DESC
        """,
        (submission_ids,),
    )
    runs_by_submission = _group_by(runs, "submission_id")
    latest_runs = {submission_id: group[0] for submission_id, group in runs_by_submission.items()}
    latest_run_ids = [run["id"] for run in latest_runs.values()]

    detectors_by_run, segments_by_run = {}, {}
    if latest_run_ids:
        detectors_by_run = _group_by(q(
            """
            SELECT run_id, detector AS name, detector_version, description, score, error, source
            FROM analysis_run_detectors
            WHERE run_id = ANY(%s)
            ORDER BY run_id, source, detector
            """,
            (latest_run_ids,),
        ), "run_id")
        segments_by_run = _group_by(q(
            """
            SELECT run_id, segment_no, excerpt, score, detector_count
            FROM analysis_run_segments
            WHERE run_id = ANY(%s)
            ORDER BY run_id, segment_no
            """,
            (latest_run_ids,),
        ), "run_id")

    legacy_ids = [submission_id for submission_id in submission_ids
                  if submission_id not in latest_runs]
    legacy_by_submission = {}
    if legacy_ids:
        legacy_by_submission = _group_by(q(
            "SELECT submission_id, detector AS name, description, score, error, source "
            "FROM submission_results WHERE submission_id = ANY(%s) "
            "ORDER BY submission_id, source, detector",
            (legacy_ids,),
        ), "submission_id")

    results = []
    for row in rows:
        submission_id = row["submission_id"]
        latest = latest_runs.get(submission_id)
        detectors = detectors_by_run.get(latest["id"], []) if latest else \
            legacy_by_submission.get(submission_id, [])
        segments = segments_by_run.get(latest["id"], []) if latest else []
        payload = _submission_envelope(
            row,
            runs_by_submission.get(submission_id, []),
            detectors,
            segments,
            baselines.get(row["student_id"]),
            generated_at=generated_at,
        )
        results.append((row, payload))
    return results


# ---------- submission ----------

def _submission_row(q, submission_id, teacher_id):
    rows = q(
        f"""
        SELECT sub.*, a.title AS assignment_title, a.due_date,
               a.created_at AS assignment_created_at,
               st.name AS student_name, st.classroom_id,
               c.name AS classroom_name,
               (sub.ocr_text IS NOT NULL AND btrim(sub.ocr_text) <> '') AS has_text,
               r.run_version, r.run_score, r.run_spread, r.run_confidence,
               r.run_agree, r.run_created_at
        FROM submissions sub
        JOIN assignments a ON a.id = sub.assignment_id
        JOIN students st ON st.id = sub.student_id
        JOIN classrooms c ON c.id = st.classroom_id
        {_LATEST_RUN}
        WHERE sub.id = %s AND a.teacher_id = %s AND c.teacher_id = %s
        """,
        (submission_id, teacher_id, teacher_id),
    )
    return rows[0] if rows else None


def _submission_envelope(row, runs, detectors, segments, baseline, generated_at=None):
    """Build one submission report from rows that may have been fetched in bulk."""
    submission_id = row.get("submission_id") or row["id"]
    latest_run = runs[0] if runs else None
    if latest_run:
        score = _number(latest_run["overall_score"])
        spread = _number(latest_run["spread"])
        confidence = latest_run["confidence"]
        words = latest_run["words"]
        version = latest_run["version"]
    else:
        score = _number(row.get("overall_score", row.get("legacy_score")))
        spread = None
        confidence = row.get("confidence", row.get("legacy_confidence"))
        words = row.get("word_count")
        version = None

    excluded = row.get("status") == "excluded"
    if excluded:
        # Excluded work stays outside the report. Keep the stored history and
        # detector rows for reference, but never present an overall score or
        # baseline comparison that could look like it counted.
        score = None
        spread = None
        baseline = None

    band = report_band(score)
    delta = round(score - baseline, 1) if score is not None and baseline is not None else None
    disagree = spread is not None and spread > DISAGREE_SPREAD
    segment_items = [
        {
            "scope": "segment",
            "segment_no": segment["segment_no"],
            "excerpt": segment["excerpt"],
            "score": _number(segment["score"]),
            "band": report_band(segment["score"]),
            "band_label": band_label(report_band(segment["score"])),
            "detector_count": segment["detector_count"],
        }
        for segment in segments
    ]
    detector_items = [
        {
            "name": detector["name"],
            "version": detector.get("detector_version"),
            "description": detector.get("description"),
            "score": _number(detector["score"]),
            "band": report_band(detector["score"]),
            "band_label": band_label(report_band(detector["score"])),
            "error": detector.get("error"),
            "source": detector.get("source") or "Built-in",
        }
        for detector in detectors
    ]
    history = [
        {
            "id": run["id"],
            "version": run["version"],
            "score": _number(run["overall_score"]),
            "band": report_band(run["overall_score"]),
            "band_label": band_label(report_band(run["overall_score"])),
            "created_at": run["created_at"].isoformat(timespec="seconds")
            if isinstance(run["created_at"], datetime) else run["created_at"],
            "is_latest": latest_run is not None and run["id"] == latest_run["id"],
        }
        for run in runs
    ]
    return {
        "header": {
            "title": f"{row['student_name']} \u2014 {row.get('assignment_title') or 'Submission'}",
            "scope": "submission",
            "context": {
                "submission_id": submission_id,
                "student_id": row["student_id"],
                "student_name": row["student_name"],
                "classroom_id": row["classroom_id"],
                "classroom_name": row.get("classroom_name"),
                "assignment_id": row["assignment_id"],
                "assignment_title": row.get("assignment_title"),
                "due_date": _iso(row.get("due_date")),
            },
        },
        "summary": {
            "score": score,
            "detectors": len([item for item in detector_items if item["score"] is not None]),
            "segments": len(segment_items),
            "runs": len(history),
            "words": words or 0,
        },
        "breakdown": {
            "submission": {
                "id": submission_id,
                "status": row.get("status"),
                "date": _iso(row.get("submitted_at") or row.get("analyzed_at")),
                "word_count": row.get("word_count"),
                "text_source": row.get("text_source"),
                "has_text": bool(row.get("has_text")),
            },
            "overall": {
                "score": score,
                "band": band,
                "band_label": band_label(band),
                "confidence": confidence,
                "spread": spread,
                "agree": not disagree,
                "disagree": disagree,
                "excluded": excluded,
                "words": words,
            },
            "baseline": {
                "earlier_average": baseline,
                "delta": delta,
                "changed": delta is not None and abs(delta) >= CHANGE_THRESHOLD,
            },
            "segments": segment_items,
            "detectors": detector_items,
            "history": history,
            "bands": BAND_META,
            "disclaimer": DISCLAIMER,
        },
        "items": segment_items,
        "meta": _meta(
            "submission", {submission_id: version} if version else {},
            generated_at=generated_at, submission_id=submission_id,
        ),
    }


def build_submission_report(submission_id, teacher_id, query_fn=None, generated_at=None):
    q = query_fn or query
    row = _submission_row(q, submission_id, teacher_id)
    if row is None:
        return None

    runs = q(
        """
        SELECT id, version, overall_score, band, confidence, spread, agree, words, created_at
        FROM analysis_runs WHERE submission_id = %s ORDER BY version DESC
        """,
        (submission_id,),
    )
    latest_run = runs[0] if runs else None
    if latest_run:
        detectors = q(
            """
            SELECT detector AS name, detector_version, description, score, error, source
            FROM analysis_run_detectors WHERE run_id = %s ORDER BY source, detector
            """,
            (latest_run["id"],),
        )
        segments = q(
            """
            SELECT segment_no, excerpt, score, detector_count
            FROM analysis_run_segments WHERE run_id = %s ORDER BY segment_no
            """,
            (latest_run["id"],),
        )
    else:
        detectors = q(
            "SELECT detector AS name, description, score, error, source "
            "FROM submission_results WHERE submission_id = %s ORDER BY source, detector",
            (submission_id,),
        )
        segments = []

    assignment = {
        "id": row["assignment_id"],
        "title": row.get("assignment_title") or "",
        "due_date": row.get("due_date"),
        "assignment_created_at": row.get("assignment_created_at"),
    }
    baseline = _baseline_map(q, teacher_id, [row["student_id"]], assignment).get(row["student_id"])
    return _submission_envelope(
        row, runs, detectors, segments, baseline, generated_at=generated_at,
    )


# ---------- dispatcher ----------

BUILDERS = {
    "class": build_class_report,
    "assignment": build_assignment_report,
    "student": build_student_report,
    "submission": build_submission_report,
}


def build_report(scope, scope_id, teacher_id, query_fn=None, **kwargs):
    builder = BUILDERS.get(scope)
    if builder is None:
        return None
    return builder(scope_id, teacher_id, query_fn=query_fn, **kwargs)
