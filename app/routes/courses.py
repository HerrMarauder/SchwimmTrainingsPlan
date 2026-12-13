from flask import Blueprint, g, redirect, render_template, request, url_for

from ..auth import login_required
from ..db import get_db
from ..helpers import (
    breadcrumb,
    folder_tree,
    format_le,
    le_deviation_pct,
    le_exact,
    le_rounded,
)
from ..permissions import (
    PERM_EDIT,
    PERM_EXPORT,
    PERM_OWNER,
    PERM_VIEW,
    at_least,
    can_manage_shares,
    course_permission,
    load_course,
    visible_courses_filter,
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
    visibility_sql, visibility_params = visible_courses_filter()
    if visibility_sql:
        conditions.append(visibility_sql)
        params.extend(visibility_params)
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


def _course_settings_from_form() -> dict:
    # Gegebenheiten des Kurses parsen; leere/ungueltige Werte -> None
    # (Ausnahme: le_minutes/le_tolerance haben sinnvolle Defaults 45/15)
    def _int(name):
        raw = request.form.get(name, "").strip()
        try:
            value = int(float(raw))
            return value if value >= 0 else None
        except (TypeError, ValueError):
            return None

    def _float(name):
        raw = request.form.get(name, "").strip().replace(",", ".")
        try:
            value = float(raw)
            return value if value >= 0 else None
        except (TypeError, ValueError):
            return None

    le_minutes = _int("le_minutes")
    preference = request.form.get("le_preference", "both")
    if preference not in ("rounded", "exact", "both"):
        preference = "both"
    tolerance = _float("le_tolerance")
    return {
        "le_minutes": le_minutes if le_minutes else 45,
        "lane_length": _float("lane_length"),
        "lanes": _int("lanes"),
        "participants": _int("participants"),
        "trainers": _int("trainers"),
        "le_preference": preference,
        "le_tolerance": tolerance if tolerance is not None else 15,
    }


WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def _save_course(db, course_id):
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    # Wochentag als Auswahl (kein Freitext), Uhrzeit separat
    weekday = request.form.get("weekday", "").strip()
    if weekday not in WEEKDAYS:
        weekday = ""
    course_time = request.form.get("course_time", "").strip()
    course_year = request.form.get("course_year", "").strip()
    folder_id = request.form.get("folder_id") or None
    if not title:
        return "Titel erforderlich.", 400
    settings = _course_settings_from_form()
    if course_id is None:
        cur = db.execute(
            "INSERT INTO courses (title, description, folder_id, weekday, course_time,"
            " course_year, le_minutes, lane_length, lanes, participants, trainers,"
            " le_preference, le_tolerance, created_by, owner_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                title,
                description,
                folder_id,
                weekday,
                course_time,
                course_year,
                settings["le_minutes"],
                settings["lane_length"],
                settings["lanes"],
                settings["participants"],
                settings["trainers"],
                settings["le_preference"],
                settings["le_tolerance"],
                g.user["id"],
                g.user["id"],
            ),
        )
        course_id = cur.lastrowid
    else:
        course, error = load_course(db, course_id, PERM_EDIT)
        if error:
            return error
        db.execute(
            "UPDATE courses SET title = ?, description = ?, folder_id = ?, weekday = ?,"
            " course_time = ?, course_year = ?,"
            " le_minutes = ?, lane_length = ?, lanes = ?, participants = ?, trainers = ?,"
            " le_preference = ?, le_tolerance = ?, updated_at = datetime('now')"
            " WHERE id = ?",
            (
                title,
                description,
                folder_id,
                weekday,
                course_time,
                course_year,
                settings["le_minutes"],
                settings["lane_length"],
                settings["lanes"],
                settings["participants"],
                settings["trainers"],
                settings["le_preference"],
                settings["le_tolerance"],
                course_id,
            ),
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

    def _le(minutes):
        # LE-Werte je Plan/Kurs gesamt gemäß Kurs-Einstellungen aufbereiten
        exact = le_exact(minutes, course["le_minutes"])
        rounded = le_rounded(minutes, course["le_minutes"], course["le_tolerance"])
        return {
            "minutes": minutes,
            "exact": format_le(exact),
            "rounded": rounded if rounded is not None else None,
            "deviation": le_deviation_pct(minutes, course["le_minutes"]),
        }

    le_plans = [_le(p["item_minutes"] or 0) for p in plans]
    total_minutes = sum(p["item_minutes"] or 0 for p in plans)
    le_total = _le(total_minutes)
    # Theorie-Anteil zaehlt in die Gesamt-LE, wird aber zusaetzlich
    # separat ausgewiesen
    theory_minutes = sum(
        p["item_minutes"] or 0 for p in plans if p["unit_type"] == "theorie"
    )
    le_theory = _le(theory_minutes)
    crumbs = breadcrumb(db, course["folder_id"])
    perm = course_permission(db, course)
    shares = []
    group_shares = []
    users = []
    groups = []
    if can_manage_shares(course):
        shares = db.execute(
            "SELECT s.*, u.username FROM course_shares s"
            " LEFT JOIN users u ON u.id = s.user_id"
            " WHERE s.course_id = ? ORDER BY (s.user_id IS NULL), u.username COLLATE NOCASE",
            (course_id,),
        ).fetchall()
        group_shares = db.execute(
            "SELECT s.*, gr.name AS group_name FROM course_group_shares s"
            " JOIN perm_groups gr ON gr.id = s.group_id"
            " WHERE s.course_id = ? ORDER BY gr.name COLLATE NOCASE",
            (course_id,),
        ).fetchall()
        users = db.execute(
            "SELECT id, username, role FROM users"
            " WHERE id != ? AND active = 1 ORDER BY username COLLATE NOCASE",
            (course["owner_id"] or -1,),
        ).fetchall()
        groups = db.execute(
            "SELECT id, name FROM perm_groups ORDER BY name COLLATE NOCASE"
        ).fetchall()
    return render_template(
        "course_detail.html",
        course=course,
        plans=plans,
        le_plans=le_plans,
        le_total=le_total,
        total_minutes=total_minutes,
        theory_minutes=theory_minutes,
        le_theory=le_theory,
        crumbs=crumbs,
        perm=perm,
        can_edit=True if perm in (PERM_EDIT, PERM_OWNER) else False,
        can_export=at_least(perm, PERM_EXPORT),
        can_manage=can_manage_shares(course),
        shares=shares,
        group_shares=group_shares,
        users=users,
        groups=groups,
    )


@bp.route("/<int:course_id>/duplicate", methods=["POST"])
@login_required
def duplicate(course_id: int):
    # Kurs inkl. aller Trainingsplaene duplizieren (ohne Freigaben),
    # neuer Besitzer ist der aktuelle Nutzer
    db = get_db()
    course, error = load_course(db, course_id, PERM_VIEW)
    if error:
        return error
    new_id = db.execute(
        "INSERT INTO courses (title, description, folder_id, weekday, course_time,"
        " course_year, le_minutes, lane_length, lanes, participants, trainers,"
        " le_preference, le_tolerance, created_by, owner_id)"
        " SELECT title || ' (Kopie)', description, folder_id, weekday, course_time,"
        " course_year, le_minutes, lane_length, lanes, participants, trainers,"
        " le_preference, le_tolerance, ?, ?"
        " FROM courses WHERE id = ?",
        (g.user["id"], g.user["id"], course_id),
    ).lastrowid
    for plan in db.execute(
        "SELECT * FROM training_plans WHERE course_id = ? ORDER BY position, id",
        (course_id,),
    ).fetchall():
        new_plan_id = db.execute(
            "INSERT INTO training_plans (course_id, title, theme, plan_date,"
            " total_duration, position, unit_type, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (new_id, plan["title"], plan["theme"], plan["plan_date"],
             plan["total_duration"], plan["position"], plan["unit_type"], g.user["id"]),
        ).lastrowid
        db.execute(
            "INSERT INTO plan_items (plan_id, exercise_id, position, duration_minutes,"
            " laps, distance_m, title, content, location, media, remarks)"
            " SELECT ?, exercise_id, position, duration_minutes, laps, distance_m,"
            " title, content, location, media, remarks FROM plan_items WHERE plan_id = ?",
            (new_plan_id, plan["id"]),
        )
        db.execute(
            "INSERT OR IGNORE INTO plan_tags (plan_id, tag_id)"
            " SELECT ?, tag_id FROM plan_tags WHERE plan_id = ?",
            (new_plan_id, plan["id"]),
        )
    db.commit()
    return redirect(url_for("courses.detail", course_id=new_id))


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
    if permission not in ("view", "export", "edit"):
        permission = "view"

    def _upsert_user_share(user_id: int):
        # Direkte Freigabe: bestehenden Eintrag ersetzen
        db.execute(
            "DELETE FROM course_shares WHERE course_id = ? AND user_id = ?",
            (course_id, user_id),
        )
        db.execute(
            "INSERT INTO course_shares (course_id, user_id, permission)"
            " VALUES (?, ?, ?)",
            (course_id, user_id, permission),
        )

    if action == "add_user":
        user_id = request.form.get("user_id", type=int)
        if user_id and db.execute(
            "SELECT 1 FROM users WHERE id = ?", (user_id,)
        ).fetchone():
            _upsert_user_share(user_id)
    elif action == "add_users":
        # Bulk: mehrere per Popup ausgewaehlte Nutzer auf einmal freigeben
        for user_id in request.form.getlist("user_ids"):
            if user_id.isdigit() and db.execute(
                "SELECT 1 FROM users WHERE id = ?", (int(user_id),)
            ).fetchone():
                _upsert_user_share(int(user_id))
    elif action == "add_group":
        group_id = request.form.get("group_id", type=int)
        if group_id and db.execute(
            "SELECT 1 FROM perm_groups WHERE id = ?", (group_id,)
        ).fetchone():
            db.execute(
                "INSERT INTO course_group_shares (course_id, group_id, permission)"
                " VALUES (?, ?, ?)"
                " ON CONFLICT(course_id, group_id) DO UPDATE SET permission = excluded.permission",
                (course_id, group_id, permission),
            )
    elif action == "remove_group":
        group_share_id = request.form.get("group_share_id", type=int)
        db.execute(
            "DELETE FROM course_group_shares WHERE id = ? AND course_id = ?",
            (group_share_id, course_id),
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
