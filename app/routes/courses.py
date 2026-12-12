from flask import Blueprint, g, redirect, render_template, request, url_for

from ..auth import login_required, role_required
from ..db import get_db
from ..helpers import breadcrumb, folder_tree

bp = Blueprint("courses", __name__, url_prefix="/courses")


@bp.route("/")
@login_required
def index():
    db = get_db()
    folder_id = request.args.get("folder", type=int)
    search = request.args.get("q", "").strip()
    crumbs = breadcrumb(db, folder_id) if folder_id else []
    tree = folder_tree(db)

    query = (
        "SELECT c.*, f.name AS folder_name,"
        " (SELECT COUNT(*) FROM training_plans p WHERE p.course_id = c.id) AS plan_count,"
        " (SELECT COALESCE(SUM(duration_minutes), 0) FROM course_units u"
        "  WHERE u.course_id = c.id) AS total_minutes"
        " FROM courses c LEFT JOIN folders f ON f.id = c.folder_id"
    )
    params = []
    conditions = []
    if folder_id:
        conditions.append("c.folder_id = ?")
        params.append(folder_id)
    if search:
        conditions.append("(c.title LIKE ? OR c.description LIKE ?)")
        params.extend([f"%{search}%", f"%{search}%"])
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY c.title COLLATE NOCASE"
    courses = db.execute(query, params).fetchall()
    return render_template(
        "courses.html",
        courses=courses,
        tree=tree,
        current_folder=folder_id,
        crumbs=crumbs,
        search=search,
    )


@bp.route("/new", methods=["GET", "POST"])
@role_required("trainer")
def create():
    db = get_db()
    if request.method == "POST":
        return _save_course(db, None)
    folder_id = request.args.get("folder")
    return render_template(
        "course_form.html", course=None, units=[], folders=_folder_options(db), folder_id=folder_id
    )


@bp.route("/<int:course_id>/edit", methods=["GET", "POST"])
@role_required("trainer")
def edit(course_id: int):
    db = get_db()
    course = db.execute("SELECT * FROM courses WHERE id = ?", (course_id,)).fetchone()
    if course is None:
        return "Kurs nicht gefunden.", 404
    if request.method == "POST":
        return _save_course(db, course_id)
    units = db.execute(
        "SELECT * FROM course_units WHERE course_id = ? ORDER BY position, id",
        (course_id,),
    ).fetchall()
    return render_template(
        "course_form.html",
        course=course,
        units=units,
        folders=_folder_options(db),
        folder_id=None,
    )


def _save_course(db, course_id):
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    weekday = request.form.get("weekday", "").strip()
    folder_id = request.form.get("folder_id") or None
    if not title:
        return "Titel erforderlich.", 400
    if course_id is None:
        cur = db.execute(
            "INSERT INTO courses (title, description, folder_id, weekday, created_by)"
            " VALUES (?, ?, ?, ?, ?)",
            (title, description, folder_id, weekday, g.user["id"]),
        )
        course_id = cur.lastrowid
    else:
        db.execute(
            "UPDATE courses SET title = ?, description = ?, folder_id = ?, weekday = ?,"
            " updated_at = datetime('now') WHERE id = ?",
            (title, description, folder_id, weekday, course_id),
        )
        db.execute("DELETE FROM course_units WHERE course_id = ?", (course_id,))
    for i in range(1, 200):
        topic = request.form.get(f"unit_topic_{i}", "").strip()
        if not topic:
            continue
        try:
            duration = int(request.form.get(f"unit_duration_{i}", "45") or 45)
        except ValueError:
            duration = 45
        notes = request.form.get(f"unit_notes_{i}", "").strip()
        db.execute(
            "INSERT INTO course_units (course_id, position, topic, duration_minutes, notes)"
            " VALUES (?, ?, ?, ?, ?)",
            (course_id, i, topic, duration, notes),
        )
    db.commit()
    return redirect(url_for("courses.detail", course_id=course_id))


@bp.route("/<int:course_id>")
@login_required
def detail(course_id: int):
    db = get_db()
    course = db.execute(
        "SELECT c.*, f.name AS folder_name FROM courses c"
        " LEFT JOIN folders f ON f.id = c.folder_id WHERE c.id = ?",
        (course_id,),
    ).fetchone()
    if course is None:
        return "Kurs nicht gefunden.", 404
    units = db.execute(
        "SELECT * FROM course_units WHERE course_id = ? ORDER BY position, id",
        (course_id,),
    ).fetchall()
    plans = db.execute(
        "SELECT p.*, (SELECT COALESCE(SUM(duration_minutes), 0) FROM plan_items i"
        " WHERE i.plan_id = p.id) AS item_minutes"
        " FROM training_plans p WHERE p.course_id = ? ORDER BY position, id",
        (course_id,),
    ).fetchall()
    crumbs = breadcrumb(db, course["folder_id"])
    return render_template(
        "course_detail.html", course=course, units=units, plans=plans, crumbs=crumbs
    )


@bp.route("/<int:course_id>/delete", methods=["POST"])
@role_required("trainer")
def delete(course_id: int):
    db = get_db()
    db.execute("DELETE FROM courses WHERE id = ?", (course_id,))
    db.commit()
    return redirect(url_for("courses.index"))


def _folder_options(db):
    rows = db.execute("SELECT id, name, parent_id FROM folders ORDER BY name COLLATE NOCASE").fetchall()
    return _indent(rows)


def _indent(rows):
    children = {}
    for r in rows:
        children.setdefault(r["parent_id"], []).append(r)
    out = []

    def walk(parent, depth):
        for r in children.get(parent, []):
            out.append({"id": r["id"], "label": "\u00a0\u00a0" * depth + r["name"]})
            walk(r["id"], depth + 1)

    walk(None, 0)
    return out
