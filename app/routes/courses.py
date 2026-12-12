from flask import Blueprint, g, redirect, render_template, request, url_for

from ..auth import login_required
from ..db import get_db
from ..helpers import breadcrumb, folder_tree
from ..permissions import (
    PERM_EDIT,
    PERM_OWNER,
    PERM_VIEW,
    can_manage_shares,
    course_permission,
    load_course,
)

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
        "SELECT c.*, f.name AS folder_name, u.username AS owner_name,"
        " (SELECT COUNT(*) FROM training_plans p WHERE p.course_id = c.id) AS plan_count,"
        " (SELECT COALESCE(SUM(i.duration_minutes), 0) FROM training_plans p"
        "  JOIN plan_items i ON i.plan_id = p.id WHERE p.course_id = c.id) AS total_minutes"
        " FROM courses c LEFT JOIN folders f ON f.id = c.folder_id"
        " LEFT JOIN users u ON u.id = c.owner_id"
    )
    params = []
    conditions = []
    if g.user["role"] not in ("admin", "kursadmin"):
        conditions.append(
            "(c.owner_id = ? OR EXISTS (SELECT 1 FROM course_shares s"
            " WHERE s.course_id = c.id AND (s.user_id = ? OR s.user_id IS NULL)))"
        )
        params.extend([g.user["id"], g.user["id"]])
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
    visible = {c["id"]: course_permission(db, c) for c in courses}
    return render_template(
        "courses.html",
        courses=courses,
        tree=tree,
        current_folder=folder_id,
        crumbs=crumbs,
        search=search,
        visible=visible,
    )


@bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    db = get_db()
    if request.method == "POST":
        return _save_course(db, None)
    folder_id = request.args.get("folder")
    return render_template(
        "course_form.html", course=None, folders=_folder_options(db), folder_id=folder_id
    )


@bp.route("/<int:course_id>/edit", methods=["GET", "POST"])
@login_required
def edit(course_id: int):
    db = get_db()
    course, error = load_course(db, course_id, PERM_EDIT)
    if error:
        return error
    if request.method == "POST":
        return _save_course(db, course_id)
    return render_template(
        "course_form.html",
        course=course,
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
            "INSERT INTO courses (title, description, folder_id, weekday, created_by, owner_id)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (title, description, folder_id, weekday, g.user["id"], g.user["id"]),
        )
        course_id = cur.lastrowid
    else:
        course, error = load_course(db, course_id, PERM_EDIT)
        if error:
            return error
        db.execute(
            "UPDATE courses SET title = ?, description = ?, folder_id = ?, weekday = ?,"
            " updated_at = datetime('now') WHERE id = ?",
            (title, description, folder_id, weekday, course_id),
        )
    db.commit()
    return redirect(url_for("courses.detail", course_id=course_id))


@bp.route("/<int:course_id>")
@login_required
def detail(course_id: int):
    db = get_db()
    course, error = load_course(db, course_id, PERM_VIEW)
    if error:
        return error
    plans = db.execute(
        "SELECT p.*, (SELECT COALESCE(SUM(duration_minutes), 0) FROM plan_items i"
        " WHERE i.plan_id = p.id) AS item_minutes"
        " FROM training_plans p WHERE p.course_id = ? ORDER BY position, id",
        (course_id,),
    ).fetchall()
    crumbs = breadcrumb(db, course["folder_id"])
    perm = course_permission(db, course)
    shares = []
    users = []
    if can_manage_shares(course):
        shares = db.execute(
            "SELECT s.*, u.username FROM course_shares s"
            " LEFT JOIN users u ON u.id = s.user_id"
            " WHERE s.course_id = ? ORDER BY (s.user_id IS NULL), u.username COLLATE NOCASE",
            (course_id,),
        ).fetchall()
        users = db.execute(
            "SELECT id, username, role FROM users"
            " WHERE id != ? AND active = 1 ORDER BY username COLLATE NOCASE",
            (course["owner_id"] or -1,),
        ).fetchall()
    return render_template(
        "course_detail.html",
        course=course,
        plans=plans,
        crumbs=crumbs,
        perm=perm,
        can_edit=True if perm in (PERM_EDIT, PERM_OWNER) else False,
        can_manage=can_manage_shares(course),
        shares=shares,
        users=users,
    )


@bp.route("/<int:course_id>/delete", methods=["POST"])
@login_required
def delete(course_id: int):
    db = get_db()
    course, error = load_course(db, course_id, PERM_OWNER)
    if error:
        return error
    db.execute("DELETE FROM courses WHERE id = ?", (course_id,))
    db.commit()
    return redirect(url_for("courses.index"))


@bp.route("/<int:course_id>/freigaben", methods=["POST"])
@login_required
def shares(course_id: int):
    db = get_db()
    course, error = load_course(db, course_id, PERM_VIEW)
    if error:
        return error
    if not can_manage_shares(course):
        return "Keine Berechtigung, Freigaben zu verwalten.", 403

    action = request.form.get("action", "")
    permission = request.form.get("permission", "view")
    if permission not in ("view", "edit"):
        permission = "view"

    if action == "add_user":
        user_id = request.form.get("user_id", type=int)
        if user_id and db.execute(
            "SELECT 1 FROM users WHERE id = ?", (user_id,)
        ).fetchone():
            db.execute(
                "DELETE FROM course_shares WHERE course_id = ? AND user_id = ?",
                (course_id, user_id),
            )
            db.execute(
                "INSERT INTO course_shares (course_id, user_id, permission)"
                " VALUES (?, ?, ?)",
                (course_id, user_id, permission),
            )
    elif action == "set_global":
        db.execute(
            "DELETE FROM course_shares WHERE course_id = ? AND user_id IS NULL",
            (course_id,),
        )
        db.execute(
            "INSERT INTO course_shares (course_id, user_id, permission)"
            " VALUES (?, NULL, ?)",
            (course_id, permission),
        )
    elif action == "remove_global":
        db.execute(
            "DELETE FROM course_shares WHERE course_id = ? AND user_id IS NULL",
            (course_id,),
        )
    elif action == "remove":
        share_id = request.form.get("share_id", type=int)
        db.execute(
            "DELETE FROM course_shares WHERE id = ? AND course_id = ?",
            (share_id, course_id),
        )
    db.commit()
    return redirect(url_for("courses.detail", course_id=course_id))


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
