"""Rebuildable rollup cache.

Rollups are derived only from immutable analysis runs (and the legacy columns
for submissions not backfilled yet). They are never the source of truth: the
report API recomputes from raw runs, while analysis, the seed script and the
backfill script refresh this cache.
"""
import json

import reporting
from helpers import query as default_query
from helpers import query_session

SCOPES = ("class", "assignment", "student")


def store_rollup(scope, scope_id, payload, query_fn=None):
    if scope not in SCOPES:
        raise ValueError(f"Unknown rollup scope: {scope}")
    q = query_fn or default_query
    q(
        """
        INSERT INTO report_rollups (scope, scope_id, payload, rebuilt_at)
        VALUES (%s, %s, %s::jsonb, now())
        ON CONFLICT (scope, scope_id)
        DO UPDATE SET payload = EXCLUDED.payload, rebuilt_at = EXCLUDED.rebuilt_at
        """,
        (scope, scope_id, json.dumps(payload)),
        fetch=False,
    )


def get_rollup(scope, scope_id, query_fn=None):
    q = query_fn or default_query
    rows = q(
        "SELECT payload, rebuilt_at FROM report_rollups WHERE scope = %s AND scope_id = %s",
        (scope, scope_id),
    )
    if not rows:
        return None
    payload = rows[0]["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    return payload


def rebuild_student(student_id, teacher_id, query_fn=None):
    if query_fn is None:
        with query_session() as q:
            return rebuild_student(student_id, teacher_id, query_fn=q)
    q = query_fn
    payload = reporting.build_student_report(student_id, teacher_id, query_fn=q)
    if payload is not None:
        store_rollup("student", student_id, payload, q)
    return payload


def rebuild_assignment(assignment_id, teacher_id, query_fn=None):
    if query_fn is None:
        with query_session() as q:
            return rebuild_assignment(assignment_id, teacher_id, query_fn=q)
    q = query_fn
    payload = reporting.build_assignment_report(assignment_id, teacher_id, query_fn=q)
    if payload is not None:
        store_rollup("assignment", assignment_id, payload, q)
    return payload


def rebuild_class(classroom_id, teacher_id, query_fn=None):
    if query_fn is None:
        with query_session() as q:
            return rebuild_class(classroom_id, teacher_id, query_fn=q)
    q = query_fn
    payload = reporting.build_class_report(classroom_id, teacher_id, query_fn=q, limit=1000)
    if payload is not None:
        store_rollup("class", classroom_id, payload, q)
    return payload


def rebuild_for_submission(submission_id, query_fn=None):
    """Refresh the student, assignment and class rollups touched by one submission."""
    if query_fn is None:
        with query_session() as q:
            return rebuild_for_submission(submission_id, query_fn=q)
    q = query_fn
    rows = q(
        """
        SELECT sub.student_id, sub.assignment_id, a.teacher_id
        FROM submissions sub JOIN assignments a ON a.id = sub.assignment_id
        WHERE sub.id = %s
        """,
        (submission_id,),
    )
    if not rows:
        return {"student": 0, "assignment": 0, "class": 0}
    row = rows[0]
    teacher_id = row["teacher_id"]
    rebuilt = {"student": 0, "assignment": 0, "class": 0}
    student_payload = reporting.build_student_report(row["student_id"], teacher_id, query_fn=q)
    if student_payload is not None:
        store_rollup("student", row["student_id"], student_payload, q)
        rebuilt["student"] = 1
    payload = reporting.build_assignment_report(row["assignment_id"], teacher_id, query_fn=q)
    if payload is not None:
        rebuilt["assignment"] = 1
        store_rollup("assignment", row["assignment_id"], payload, q)
    rooms = q(
        """
        SELECT classroom_id AS id FROM assignment_classrooms WHERE assignment_id = %s
        UNION
        SELECT classroom_id AS id FROM assignments
        WHERE id = %s AND classroom_id IS NOT NULL
        """,
        (row["assignment_id"], row["assignment_id"]),
    )
    for room in rooms:
        payload = reporting.build_class_report(room["id"], teacher_id, query_fn=q, limit=1000)
        if payload is not None:
            rebuilt["class"] += 1
            store_rollup("class", room["id"], payload, q)
    return rebuilt


def rebuild_all(query_fn=None):
    """Rebuild every rollup for every teacher (seed, backfill, maintenance)."""
    if query_fn is None:
        with query_session() as q:
            return rebuild_all(query_fn=q)
    q = query_fn
    counts = {"class": 0, "assignment": 0, "student": 0}
    for row in q("SELECT id, teacher_id FROM classrooms"):
        payload = reporting.build_class_report(row["id"], row["teacher_id"], query_fn=q, limit=1000)
        if payload is not None:
            store_rollup("class", row["id"], payload, q)
            counts["class"] += 1
    for row in q("SELECT id, teacher_id FROM assignments"):
        payload = reporting.build_assignment_report(row["id"], row["teacher_id"], query_fn=q)
        if payload is not None:
            store_rollup("assignment", row["id"], payload, q)
            counts["assignment"] += 1
    for row in q(
        "SELECT st.id, c.teacher_id FROM students st JOIN classrooms c ON c.id = st.classroom_id"
    ):
        payload = reporting.build_student_report(row["id"], row["teacher_id"], query_fn=q)
        if payload is not None:
            store_rollup("student", row["id"], payload, q)
            counts["student"] += 1
    return counts
