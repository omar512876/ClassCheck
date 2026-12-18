"""Isolated 3D classroom area.

The 3D page (Three.js, room.js and room.css) is served only from this blueprint
so normal pages stay lean. The teacher picks a class on /room first.
"""
from flask import Blueprint, abort, render_template, session

import reports
import room_i18n
from helpers import login_required, query

bp = Blueprint("room", __name__)


@bp.route("/room")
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
    return render_template("room_index.html", classrooms=classrooms, tr=room_i18n.t)


@bp.route("/reports/class/<int:classroom_id>/room")
@bp.route("/room/class/<int:classroom_id>")
@login_required
def class_room(classroom_id):
    teacher_id = session["user_id"]
    payload = reports._build("class", classroom_id, teacher_id, offset=0, limit=reports.GRID_LIMIT)
    if payload is None:
        abort(404)
    classroom = {
        "id": classroom_id,
        "name": payload["header"]["title"],
        "school_year": payload["header"]["context"].get("school_year"),
    }
    return render_template("report_room.html", classroom=classroom, report=payload, tr=room_i18n.t)
