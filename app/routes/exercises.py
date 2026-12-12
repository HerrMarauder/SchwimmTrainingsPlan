from flask import Blueprint, g, redirect, render_template, request, url_for

from ..auth import login_required, role_required
from ..db import get_db
from ..helpers import set_exercise_tags, tags_for_exercise

bp = Blueprint("exercises", __name__, url_prefix="/exercises")


@bp.route("/")
@login_required
def index():
    db = get_db()
    search = request.args.get("q", "").strip()
    category_id = request.args.get("category", type=int)
    tag = request.args.get("tag", "").strip()

    query = (
        "SELECT e.*, c.name AS category_name,"
        " (SELECT GROUP_CONCAT(t.name, ', ') FROM tags t"
        "  JOIN exercise_tags et ON et.tag_id = t.id WHERE et.exercise_id = e.id) AS tag_list"
        " FROM exercises e LEFT JOIN categories c ON c.id = e.category_id"
    )
    params = []
    conditions = []
    if search:
        conditions.append(
            "(e.title LIKE ? OR e.content LIKE ? OR e.media LIKE ? OR e.remarks LIKE ?)"
        )
        params.extend([f"%{search}%"] * 4)
    if category_id:
        conditions.append("e.category_id = ?")
        params.append(category_id)
    if tag:
        conditions.append(
            "e.id IN (SELECT et.exercise_id FROM exercise_tags et JOIN tags t ON t.id = et.tag_id WHERE t.name = ? COLLATE NOCASE)"
        )
        params.append(tag)
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY e.title COLLATE NOCASE"
    exercises = db.execute(query, params).fetchall()

    categories = db.execute(
        "SELECT c.*, (SELECT COUNT(*) FROM exercises e WHERE e.category_id = c.id) AS cnt"
        " FROM categories c ORDER BY c.name COLLATE NOCASE"
    ).fetchall()
    tags = db.execute(
        "SELECT t.name, COUNT(et.exercise_id) AS cnt FROM tags t"
        " JOIN exercise_tags et ON et.tag_id = t.id GROUP BY t.id ORDER BY t.name COLLATE NOCASE"
    ).fetchall()
    return render_template(
        "exercises.html",
        exercises=exercises,
        categories=categories,
        tags=tags,
        search=search,
        current_category=category_id,
        current_tag=tag,
    )


@bp.route("/new", methods=["GET", "POST"])
@role_required("trainer")
def create():
    db = get_db()
    if request.method == "POST":
        return _save(db, None)
    categories = db.execute("SELECT * FROM categories ORDER BY name").fetchall()
    return render_template("exercise_form.html", exercise=None, categories=categories, tags="")


@bp.route("/<int:exercise_id>/edit", methods=["GET", "POST"])
@role_required("trainer")
def edit(exercise_id: int):
    db = get_db()
    exercise = db.execute("SELECT * FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
    if exercise is None:
        return "Übung nicht gefunden.", 404
    if request.method == "POST":
        return _save(db, exercise_id)
    categories = db.execute("SELECT * FROM categories ORDER BY name").fetchall()
    return render_template(
        "exercise_form.html",
        exercise=exercise,
        categories=categories,
        tags=tags_for_exercise(db, exercise_id),
    )


def _save(db, exercise_id):
    title = request.form.get("title", "").strip()
    if not title:
        return "Titel erforderlich.", 400
    category_id = request.form.get("category_id") or None
    new_category = request.form.get("new_category", "").strip()
    if new_category:
        row = db.execute(
            "SELECT id FROM categories WHERE name = ?", (new_category,)
        ).fetchone()
        if row:
            category_id = row["id"]
        else:
            category_id = db.execute(
                "INSERT INTO categories (name) VALUES (?)", (new_category,)
            ).lastrowid
    values = (
        title,
        request.form.get("content", "").strip(),
        request.form.get("location", "").strip(),
        request.form.get("media", "").strip(),
        request.form.get("remarks", "").strip(),
        category_id,
    )
    if exercise_id is None:
        cur = db.execute(
            "INSERT INTO exercises (title, content, location, media, remarks, category_id, created_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (*values, g.user["id"]),
        )
        exercise_id = cur.lastrowid
    else:
        db.execute(
            "UPDATE exercises SET title = ?, content = ?, location = ?, media = ?,"
            " remarks = ?, category_id = ?, updated_at = datetime('now') WHERE id = ?",
            (*values, exercise_id),
        )
    set_exercise_tags(db, exercise_id, request.form.get("tags", ""))
    db.commit()
    return redirect(url_for("exercises.index"))


@bp.route("/<int:exercise_id>/delete", methods=["POST"])
@role_required("trainer")
def delete(exercise_id: int):
    db = get_db()
    db.execute("DELETE FROM exercises WHERE id = ?", (exercise_id,))
    db.commit()
    return redirect(url_for("exercises.index"))


@bp.route("/<int:exercise_id>")
@login_required
def get_json(exercise_id: int):
    db = get_db()
    exercise = db.execute(
        "SELECT id, title, content, location, media, remarks, category_id"
        " FROM exercises WHERE id = ?",
        (exercise_id,),
    ).fetchone()
    if exercise is None:
        return {"error": "not found"}, 404
    return dict(exercise)


@bp.route("/categories/new", methods=["POST"])
@role_required("trainer")
def new_category():
    db = get_db()
    name = request.form.get("name", "").strip()
    if name:
        db.execute("INSERT OR IGNORE INTO categories (name) VALUES (?)", (name,))
        db.commit()
    return redirect(url_for("exercises.index"))
