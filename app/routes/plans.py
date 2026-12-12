from flask import Blueprint, Response, g, redirect, render_template, request, url_for

from ..auth import login_required, role_required
from ..db import get_db
from ..exports.pdf import render_course_pdf, render_plan_pdf
from ..exports.xlsx import render_course_xlsx, render_plan_xlsx
from ..helpers import set_plan_tags, tags_for_plan

bp = Blueprint("plans", __name__)


@bp.route("/courses/<int:course_id>/plans/new", methods=["GET", "POST"])
@role_required("trainer")
def create(course_id: int):
    db = get_db()
    course = db.execute("SELECT * FROM courses WHERE id = ?", (course_id,)).fetchone()
    if course is None:
        return "Kurs nicht gefunden.", 404
    if request.method == "POST":
        return _save_plan(db, course_id, None)
    exercises = db.execute(
        "SELECT id, title FROM exercises ORDER BY title COLLATE NOCASE"
    ).fetchall()
    return render_template(
        "plan_form.html", course=course, plan=None, items=[], exercises=exercises, tags=""
    )


@bp.route("/plans/<int:plan_id>")
@login_required
def detail(plan_id: int):
    db = get_db()
    plan = db.execute(
        "SELECT p.*, c.title AS course_title, c.id AS course_id FROM training_plans p"
        " JOIN courses c ON c.id = p.course_id WHERE p.id = ?",
        (plan_id,),
    ).fetchone()
    if plan is None:
        return "Plan nicht gefunden.", 404
    items = db.execute(
        "SELECT i.*, e.title AS exercise_title FROM plan_items i"
        " LEFT JOIN exercises e ON e.id = i.exercise_id"
        " WHERE i.plan_id = ? ORDER BY i.position, i.id",
        (plan_id,),
    ).fetchall()
    total = sum(i["duration_minutes"] for i in items)
    return render_template(
        "plan_detail.html", plan=plan, items=items, total=total, plan_number=_plan_number(db, plan)
    )


@bp.route("/plans/<int:plan_id>/edit", methods=["GET", "POST"])
@role_required("trainer")
def edit(plan_id: int):
    db = get_db()
    plan = db.execute("SELECT * FROM training_plans WHERE id = ?", (plan_id,)).fetchone()
    if plan is None:
        return "Plan nicht gefunden.", 404
    if request.method == "POST":
        return _save_plan(db, plan["course_id"], plan_id)
    items = db.execute(
        "SELECT * FROM plan_items WHERE plan_id = ? ORDER BY position, id",
        (plan_id,),
    ).fetchall()
    exercises = db.execute(
        "SELECT id, title FROM exercises ORDER BY title COLLATE NOCASE"
    ).fetchall()
    return render_template(
        "plan_form.html",
        course={"id": plan["course_id"], "title": ""},
        plan=plan,
        items=items,
        exercises=exercises,
        tags=tags_for_plan(db, plan_id),
    )


def _save_plan(db, course_id, plan_id):
    title = request.form.get("title", "").strip()
    if not title:
        return "Titel erforderlich.", 400
    theme = request.form.get("theme", "").strip()
    plan_date = request.form.get("plan_date", "").strip()
    values = (title, theme, plan_date, course_id)
    if plan_id is None:
        nxt = db.execute(
            "SELECT COALESCE(MAX(position), 0) + 1 AS p FROM training_plans WHERE course_id = ?",
            (course_id,),
        ).fetchone()["p"]
        cur = db.execute(
            "INSERT INTO training_plans (title, theme, plan_date, course_id, position, created_by)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (*values, nxt, g.user["id"]),
        )
        plan_id = cur.lastrowid
    else:
        db.execute(
            "UPDATE training_plans SET title = ?, theme = ?, plan_date = ?,"
            " updated_at = datetime('now') WHERE id = ?",
            (title, theme, plan_date, plan_id),
        )
        db.execute("DELETE FROM plan_items WHERE plan_id = ?", (plan_id,))
    position = 0
    for i in range(1, 200):
        content = request.form.get(f"item_content_{i}", "").strip()
        title_i = request.form.get(f"item_title_{i}", "").strip()
        if not content and not title_i:
            continue
        try:
            duration = int(request.form.get(f"item_duration_{i}", "0") or 0)
        except ValueError:
            duration = 0
        exercise_id = request.form.get(f"item_exercise_{i}") or None
        db.execute(
            "INSERT INTO plan_items (plan_id, exercise_id, position, duration_minutes,"
            " title, content, location, media, remarks)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                plan_id,
                exercise_id,
                position,
                duration,
                title_i,
                content,
                request.form.get(f"item_location_{i}", "").strip(),
                request.form.get(f"item_media_{i}", "").strip(),
                request.form.get(f"item_remarks_{i}", "").strip(),
            ),
        )
        position += 1
    set_plan_tags(db, plan_id, request.form.get("tags", ""))
    db.commit()
    return redirect(url_for("plans.detail", plan_id=plan_id))


@bp.route("/plans/<int:plan_id>/delete", methods=["POST"])
@role_required("trainer")
def delete(plan_id: int):
    db = get_db()
    row = db.execute("SELECT course_id FROM training_plans WHERE id = ?", (plan_id,)).fetchone()
    db.execute("DELETE FROM training_plans WHERE id = ?", (plan_id,))
    db.commit()
    if row:
        return redirect(url_for("courses.detail", course_id=row["course_id"]))
    return redirect(url_for("courses.index"))


def _plan_number(db, plan) -> int:
    rows = db.execute(
        "SELECT id FROM training_plans WHERE course_id = ? ORDER BY position, id",
        (plan["course_id"],),
    ).fetchall()
    for idx, row in enumerate(rows, start=1):
        if row["id"] == plan["id"]:
            return idx
    return 1


def _plans_with_items(db, course_id: int):
    plans = db.execute(
        "SELECT * FROM training_plans WHERE course_id = ? ORDER BY position, id",
        (course_id,),
    ).fetchall()
    result = []
    for number, plan in enumerate(plans, start=1):
        items = db.execute(
            "SELECT i.*, e.title AS exercise_title FROM plan_items i"
            " LEFT JOIN exercises e ON e.id = i.exercise_id"
            " WHERE i.plan_id = ? ORDER BY i.position, i.id",
            (plan["id"],),
        ).fetchall()
        result.append((plan, items, number))
    return result


@bp.route("/plans/<int:plan_id>/export.pdf")
@login_required
def export_pdf(plan_id: int):
    db = get_db()
    plan = db.execute(
        "SELECT p.*, c.title AS course_title FROM training_plans p"
        " JOIN courses c ON c.id = p.course_id WHERE p.id = ?",
        (plan_id,),
    ).fetchone()
    if plan is None:
        return "Plan nicht gefunden.", 404
    items = db.execute(
        "SELECT i.*, e.title AS exercise_title FROM plan_items i"
        " LEFT JOIN exercises e ON e.id = i.exercise_id"
        " WHERE i.plan_id = ? ORDER BY i.position, i.id",
        (plan_id,),
    ).fetchall()
    pdf = render_plan_pdf(plan, items, _plan_number(db, plan))
    filename = _filename(plan["title"], "pdf")
    return Response(
        pdf,
        mimetype="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@bp.route("/plans/<int:plan_id>/export.xlsx")
@login_required
def export_xlsx(plan_id: int):
    db = get_db()
    plan = db.execute(
        "SELECT p.*, c.title AS course_title FROM training_plans p"
        " JOIN courses c ON c.id = p.course_id WHERE p.id = ?",
        (plan_id,),
    ).fetchone()
    if plan is None:
        return "Plan nicht gefunden.", 404
    items = db.execute(
        "SELECT i.*, e.title AS exercise_title FROM plan_items i"
        " LEFT JOIN exercises e ON e.id = i.exercise_id"
        " WHERE i.plan_id = ? ORDER BY i.position, i.id",
        (plan_id,),
    ).fetchall()
    data = render_plan_xlsx(plan, items, _plan_number(db, plan))
    filename = _filename(plan["title"], "xlsx")
    return Response(
        data,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


def _filename(title: str, ext: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_ " else "" for c in title).strip()
    safe = safe.replace(" ", "_")[:60] or "plan"
    return f"{safe}.{ext}"


@bp.route("/courses/<int:course_id>/export.pdf")
@login_required
def export_course_pdf(course_id: int):
    db = get_db()
    course = db.execute("SELECT * FROM courses WHERE id = ?", (course_id,)).fetchone()
    if course is None:
        return "Kurs nicht gefunden.", 404
    plans_with_items = _plans_with_items(db, course_id)
    pdf = render_course_pdf(course, plans_with_items)
    safe = "".join(c if c.isalnum() or c in "-_ " else "" for c in course["title"]).strip()
    safe = safe.replace(" ", "_")[:60] or "kurs"
    return Response(
        pdf,
        mimetype="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={safe}_gesamtplan.pdf"},
    )


@bp.route("/courses/<int:course_id>/export.xlsx")
@login_required
def export_course_xlsx(course_id: int):
    db = get_db()
    course = db.execute("SELECT * FROM courses WHERE id = ?", (course_id,)).fetchone()
    if course is None:
        return "Kurs nicht gefunden.", 404
    plans_with_items = _plans_with_items(db, course_id)
    data = render_course_xlsx(course, plans_with_items)
    safe = "".join(c if c.isalnum() or c in "-_ " else "" for c in course["title"]).strip()
    safe = safe.replace(" ", "_")[:60] or "kurs"
    return Response(
        data,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={safe}_gesamtplan.xlsx"},
    )
