"""Reports: one page, one report shell, one envelope for every scope.

Routes:
  GET  /reports                              class picker
  GET  /reports/class/<id>                   interactive report shell (grid)
  GET  /api/reports/<scope>/<id>             JSON envelope (class|assignment|student|submission)
  POST /api/reports/<scope>/<id>/snapshot    freeze a copy and return a share link
  GET  /reports/snapshot/<token>             read-only frozen report
  GET  /reports/print/<scope>/<id>           print-ready report (browser Save as PDF)
  GET  /reports/export/class/<id>.zip        one print-ready file per student
  GET  /reports/export/assignment/<id>.zip   one print-ready file per student submission
"""
import io
import json
import re
import secrets
import zipfile
from datetime import date, datetime

from flask import (
    Blueprint, abort, jsonify, render_template, request, send_file,
    session, url_for,
)

from helpers import apology, login_required, query, query_session
import reporting

bp = Blueprint("reports", __name__)

SCOPES = ("class", "assignment", "student", "submission")
GRID_LIMIT = 500
API_DEFAULT_LIMIT = 200
API_MAX_LIMIT = 500
FULL_LIMIT = 10000  # frozen copies and print views are not truncated at the grid limit


# ---------- helpers ----------

def _parse_window():
    def number(name, default, maximum=None, minimum=0):
        try:
            value = int(request.args.get(name, default))
        except (TypeError, ValueError):
            return default
        if value < minimum:
            return default
        return min(value, maximum) if maximum is not None else value

    offset = number("offset", 0)
    limit = number("limit", API_DEFAULT_LIMIT, maximum=API_MAX_LIMIT, minimum=1)
    return offset, limit


def _build(scope, scope_id, teacher_id, offset=0, limit=GRID_LIMIT, query_fn=None):
    if query_fn is None:
        # Reuse one connection for all of a report's reads. That is the
        # difference between a quick drawer and a multi-second wait when the
        # database is hosted far away.
        with query_session() as session_query:
            return _build(scope, scope_id, teacher_id, offset=offset, limit=limit,
                          query_fn=session_query)
    if scope == "class":
        return reporting.build_class_report(
            scope_id, teacher_id, query_fn=query_fn, offset=offset, limit=limit,
        )
    return reporting.build_report(scope, scope_id, teacher_id, query_fn=query_fn)


def _iso_ts(value):
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    return value


def _create_snapshot(teacher_id, scope, scope_id, payload):
    token = secrets.token_urlsafe(24)
    rows = query(
        """
        INSERT INTO report_snapshots
            (teacher_id, scope, scope_id, title, payload, share_token)
        VALUES (%s, %s, %s, %s, %s::jsonb, %s)
        RETURNING id, share_token, created_at
        """,
        (
            teacher_id, scope, scope_id, payload["header"]["title"],
            json.dumps(payload), token,
        ),
    )
    if not rows:
        return {"id": None, "token": token, "created_at": None}
    row = rows[0]
    return {
        "id": row.get("id"),
        "token": row.get("share_token") or token,
        "created_at": row.get("created_at"),
    }


def _create_snapshots(teacher_id, entries):
    """Freeze several reports in one INSERT (used by the batch ZIP exports)."""
    if not entries:
        return []
    tokens = [secrets.token_urlsafe(24) for _ in entries]
    placeholders, params = [], []
    for (_, scope, scope_id, payload), token in zip(entries, tokens):
        placeholders.append("(%s, %s, %s, %s, %s::jsonb, %s)")
        params.extend((
            teacher_id, scope, scope_id, payload["header"]["title"],
            json.dumps(payload), token,
        ))
    rows = query(
        "INSERT INTO report_snapshots "
        "(teacher_id, scope, scope_id, title, payload, share_token) VALUES " +
        ", ".join(placeholders) +
        " RETURNING id, share_token, created_at",
        tuple(params),
    ) or []
    by_token = {row.get("share_token"): row for row in rows}
    created = []
    for token in tokens:
        row = by_token.get(token)
        created.append({
            "id": row.get("id") if row else None,
            "token": (row.get("share_token") if row else None) or token,
            "created_at": row.get("created_at") if row else None,
        })
    return created


def _snapshot_context(created, scope, scope_id, title):
    return {
        "id": created.get("id"),
        "scope": scope,
        "scope_id": scope_id,
        "title": title,
        "created_at": created.get("created_at"),
        "share_token": created.get("token"),
    }


def _slug(value, fallback="report"):
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", value or "").strip("-").lower()
    return cleaned[:40] or fallback


# ---------- pages ----------

@bp.route("/reports")
@login_required
def index():
    classrooms = query(
        """
        SELECT c.id, c.name, c.school_year,
               (SELECT COUNT(*) FROM students st WHERE st.classroom_id = c.id) AS student_count,
               (SELECT COUNT(*) FROM assignments a
                WHERE a.teacher_id = c.teacher_id
                  AND (a.classroom_id = c.id OR EXISTS (
                      SELECT 1 FROM assignment_classrooms ac
                      WHERE ac.assignment_id = a.id AND ac.classroom_id = c.id))) AS assignment_count
        FROM classrooms c
        WHERE c.teacher_id = %s
        ORDER BY c.name, c.id
        """,
        (session["user_id"],),
    )
    return render_template("reports_index.html", classrooms=classrooms)


@bp.route("/reports/class/<int:classroom_id>")
@login_required
def class_page(classroom_id):
    teacher_id = session["user_id"]
    payload = _build("class", classroom_id, teacher_id, offset=0, limit=GRID_LIMIT)
    if payload is None:
        abort(404)
    classes = query(
        "SELECT id, name FROM classrooms WHERE teacher_id = %s ORDER BY name, id",
        (teacher_id,),
    )
    classroom = {
        "id": classroom_id,
        "name": payload["header"]["title"],
        "school_year": payload["header"]["context"].get("school_year"),
    }
    return render_template(
        "reports.html",
        classroom=classroom,
        report=payload,
        classes=classes,
        grid_limit=GRID_LIMIT,
    )


# ---------- JSON API (one envelope for every scope) ----------

@bp.route("/api/reports/<scope>/<int:scope_id>")
def api_report(scope, scope_id):
    teacher_id = session.get("user_id")
    if teacher_id is None:
        return jsonify({"error": "Login required"}), 401
    if scope not in SCOPES:
        return jsonify({"error": "Unknown report scope"}), 404
    offset, limit = _parse_window()
    payload = _build(scope, scope_id, teacher_id, offset=offset, limit=limit)
    if payload is None:
        return jsonify({"error": "Report not found"}), 404
    return jsonify(payload)


@bp.post("/api/reports/<scope>/<int:scope_id>/snapshot")
@login_required
def api_snapshot(scope, scope_id):
    if scope not in SCOPES:
        return jsonify({"error": "Unknown report scope"}), 404
    teacher_id = session["user_id"]
    payload = _build(scope, scope_id, teacher_id, offset=0, limit=FULL_LIMIT)
    if payload is None:
        return jsonify({"error": "Report not found"}), 404
    created = _create_snapshot(teacher_id, scope, scope_id, payload)
    return jsonify({
        "id": created["id"],
        "token": created["token"],
        "url": url_for("reports.snapshot", token=created["token"]),
        "created_at": _iso_ts(created["created_at"]),
    }), 201


# ---------- frozen snapshots & print ----------

@bp.route("/reports/snapshot/<token>")
def snapshot(token):
    if not token or len(token) > 128:
        abort(404)
    rows = query(
        "SELECT id, scope, scope_id, title, payload, share_token, created_at "
        "FROM report_snapshots WHERE share_token = %s",
        (token,),
    )
    if not rows:
        abort(404)
    snap = rows[0]
    payload = snap["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    return render_template(
        "report_frozen.html", report=payload, snapshot=snap, shared=True, print_view=False,
    )


@bp.route("/reports/print/<scope>/<int:scope_id>")
@login_required
def print_report(scope, scope_id):
    if scope not in SCOPES:
        abort(404)
    teacher_id = session["user_id"]
    payload = _build(scope, scope_id, teacher_id, offset=0, limit=FULL_LIMIT)
    if payload is None:
        abort(404)
    created = _create_snapshot(teacher_id, scope, scope_id, payload)
    snap = _snapshot_context(created, scope, scope_id, payload["header"]["title"])
    return render_template(
        "report_frozen.html", report=payload, snapshot=snap, shared=False, print_view=True,
    )


# ---------- exports ----------

def _zip_reports(teacher_id, entries):
    """entries: (filename, scope, scope_id, payload). Returns a BytesIO zip."""
    entries = list(entries)
    creations = _create_snapshots(teacher_id, entries)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for (filename, scope, scope_id, payload), created in zip(entries, creations):
            snap = _snapshot_context(created, scope, scope_id, payload["header"]["title"])
            html = render_template("report_frozen.html", report=payload, snapshot=snap,
                                   shared=False, print_view=False)
            archive.writestr(filename, html)
    buffer.seek(0)
    return buffer


@bp.route("/reports/export/class/<int:classroom_id>.zip")
@login_required
def export_class_zip(classroom_id):
    teacher_id = session["user_id"]
    rooms = query(
        "SELECT id, name FROM classrooms WHERE id = %s AND teacher_id = %s",
        (classroom_id, teacher_id),
    )
    if not rooms:
        abort(404)
    with query_session() as session_query:
        reports = reporting.build_class_student_reports(
            classroom_id, teacher_id, query_fn=session_query,
        )
    entries = [
        (
            f"{_slug(student['name'])}-{student['id']}.html",
            "student", student["id"], payload,
        )
        for student, payload in (reports or [])
    ]
    if not entries:
        return apology("There are no students to export in this class yet.", 404)
    archive = _zip_reports(teacher_id, entries)
    return send_file(
        archive, mimetype="application/zip", as_attachment=True,
        download_name=f"reports-class-{classroom_id}.zip",
    )


@bp.route("/reports/export/assignment/<int:assignment_id>.zip")
@login_required
def export_assignment_zip(assignment_id):
    teacher_id = session["user_id"]
    with query_session() as session_query:
        reports = reporting.build_assignment_submission_reports(
            assignment_id, teacher_id, query_fn=session_query,
        )
    if reports is None:
        abort(404)
    entries = [
        (
            f"{_slug(row.get('student_name'))}-{row['submission_id']}.html",
            "submission", row["submission_id"], payload,
        )
        for row, payload in reports
    ]
    if not entries:
        return apology("There are no submissions to export for this assignment yet.", 404)
    archive = _zip_reports(teacher_id, entries)
    return send_file(
        archive, mimetype="application/zip", as_attachment=True,
        download_name=f"reports-assignment-{assignment_id}.zip",
    )
