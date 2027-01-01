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
from datetime import date, datetime, timedelta, timezone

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
SNAPSHOT_MAX_AGE = timedelta(days=30)  # share links expire; re-freeze for a new one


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


STRIP_WIDTH = 320
STRIP_LEFT = 24
STRIP_RIGHT = 296


def _strip_rows(count):
    if count <= 1:
        return [51.0], 84.0
    if count <= 4:
        return [
            round(18 + (84 - 18) * index / (count - 1), 1)
            for index in range(count)
        ], 84.0
    rows = [18 + 22 * index for index in range(count)]
    return rows, float(rows[-1])


def build_class_strips(report):
    """Geometry for the class report's strips view, built from the report cells."""
    breakdown = (report or {}).get("breakdown") or {}
    assignments = breakdown.get("assignments") or []
    strips = []
    for student in (report or {}).get("items") or []:
        cells = student.get("cells") or []
        rows, row_bottom = _strip_rows(len(cells))
        axis_y = round(row_bottom + 14.0, 1)

        def x_at(score):
            value = max(0.0, min(100.0, float(score)))
            return round(STRIP_LEFT + (STRIP_RIGHT - STRIP_LEFT) * value / 100.0, 1)

        scored = [(index, cell) for index, cell in enumerate(cells)
                  if cell.get("score") is not None]
        latest_index = scored[-1][0] if scored else None
        earlier = [cell for index, cell in scored if index < latest_index]
        usual_low = min(float(cell["score"]) for cell in earlier) if earlier else None
        usual_high = max(float(cell["score"]) for cell in earlier) if earlier else None

        markers = []
        for index, cell in scored:
            title = cell.get("assignment_title") or (
                assignments[index].get("title") if index < len(assignments) else ""
            ) or ""
            band = cell.get("band")
            if band not in ("low", "mixed", "high"):
                band = "mixed"
            markers.append({
                "number": index + 1,
                "assignment_title": title,
                "score": int(round(float(cell["score"]))),
                "band": band,
                "x": x_at(cell["score"]),
                "y": rows[index],
                "changed": bool(cell.get("changed")),
                "disagree": bool(cell.get("disagree")),
                "is_latest": index == latest_index,
            })

        paths = []
        run = []
        previous = None
        for marker, (index, _) in zip(markers, scored):
            if run and index != previous + 1:
                if len(run) > 1:
                    paths.append("M " + " L ".join(
                        "%s %s" % (point["x"], point["y"]) for point in run
                    ))
                run = []
            run.append(marker)
            previous = index
        if len(run) > 1:
            paths.append("M " + " L ".join(
                "%s %s" % (point["x"], point["y"]) for point in run
            ))

        band = None
        if usual_low is not None and usual_high is not None:
            left = x_at(usual_low) - 3.0
            right = x_at(usual_high) + 3.0
            if right - left < 12.0:
                middle = (left + right) / 2.0
                left, right = middle - 6.0, middle + 6.0
            left = max(8.0, left)
            right = min(STRIP_WIDTH - 8.0, right)
            band = {
                "x": round(left, 1),
                "width": round(right - left, 1),
                "y": round(rows[0] - 12.0, 1),
                "height": round(rows[-1] - rows[0] + 24.0, 1),
            }

        strips.append({
            "id": student["id"],
            "name": student["name"],
            "average": student.get("average"),
            "changed_count": student.get("changed_count") or 0,
            "needs_attention": bool(student.get("needs_attention")),
            "width": STRIP_WIDTH,
            "height": round(row_bottom + 36.0, 1),
            "axis_x1": STRIP_LEFT,
            "axis_x2": STRIP_RIGHT,
            "axis_y": axis_y,
            "axis_label_y": round(axis_y + 12.0, 1),
            "mid_x": x_at(50),
            "band": band,
            "markers": markers,
            "paths": paths,
            "usual_low": round(usual_low, 1) if usual_low is not None else None,
            "usual_high": round(usual_high, 1) if usual_high is not None else None,
            "latest": markers[-1] if markers else None,
        })
    return strips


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
        strips=build_class_strips(payload),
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
        "FROM report_snapshots WHERE share_token = %s "
        "AND created_at > now() - (%s * interval '1 day')",
        (token, SNAPSHOT_MAX_AGE.days),
    )
    if not rows:
        abort(404)
    snap = rows[0]
    created_at = snap.get("created_at")
    if isinstance(created_at, datetime):
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - created_at > SNAPSHOT_MAX_AGE:
            abort(404)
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
