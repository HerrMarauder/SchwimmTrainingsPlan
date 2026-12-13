from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from ..auth import login_required
from ..db import get_db

bp = Blueprint("groups", __name__, url_prefix="/groups")


def _can_manage_groups(user) -> bool:
    # Gruppen verwaltet nur wer auch app-weit verwaltet: Admin + Kursadmin
    return user is not None and user["role"] in ("admin", "kursadmin")


@bp.route("/")
@login_required
def index():
    if not _can_manage_groups(g.user):
        return "Zugriff verweigert.", 403
    db = get_db()
    groups = db.execute(
        "SELECT gr.*, COUNT(m.user_id) AS member_count"
        " FROM perm_groups gr"
        " LEFT JOIN perm_group_members m ON m.group_id = gr.id"
        " GROUP BY gr.id ORDER BY gr.name COLLATE NOCASE"
    ).fetchall()
    members = {}
    for row in db.execute(
        "SELECT m.group_id, u.id, u.username, u.role FROM perm_group_members m"
        " JOIN users u ON u.id = m.user_id ORDER BY u.username COLLATE NOCASE"
    ):
        members.setdefault(row["group_id"], []).append(row)
    # Auswahl: alle aktiven Nutzer, in keiner Gruppe zum Zeitpunkt des Renderens
    all_users = db.execute(
        "SELECT id, username, role FROM users WHERE active = 1"
        " ORDER BY username COLLATE NOCASE"
    ).fetchall()
    return render_template(
        "groups.html", groups=groups, members=members, all_users=all_users,
    )


@bp.route("/new", methods=["POST"])
@login_required
def create():
    if not _can_manage_groups(g.user):
        return "Zugriff verweigert.", 403
    db = get_db()
    name = request.form.get("name", "").strip()
    if not name:
        flash("Name erforderlich.", "error")
    elif db.execute(
        "SELECT 1 FROM perm_groups WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone():
        flash("Gruppe existiert bereits.", "error")
    else:
        db.execute(
            "INSERT INTO perm_groups (name, created_by) VALUES (?, ?)",
            (name, g.user["id"]),
        )
        db.commit()
    return redirect(url_for("groups.index"))


@bp.route("/<int:group_id>/delete", methods=["POST"])
@login_required
def delete(group_id: int):
    if not _can_manage_groups(g.user):
        return "Zugriff verweigert.", 403
    db = get_db()
    # Kurs-Freigaben der Gruppe mit loeschen (CASCADE ueber course_group_shares)
    db.execute("DELETE FROM perm_groups WHERE id = ?", (group_id,))
    db.commit()
    return redirect(url_for("groups.index"))


@bp.route("/<int:group_id>/members", methods=["POST"])
@login_required
def members(group_id: int):
    if not _can_manage_groups(g.user):
        return "Zugriff verweigert.", 403
    db = get_db()
    if db.execute("SELECT 1 FROM perm_groups WHERE id = ?", (group_id,)).fetchone() is None:
        return "Gruppe nicht gefunden.", 404
    action = request.form.get("action", "")
    if action == "add":
        # Bulk: mehrere ausgewaehlte Nutzer auf einmal aufnehmen
        for user_id in request.form.getlist("user_ids"):
            if db.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone():
                db.execute(
                    "INSERT OR IGNORE INTO perm_group_members (group_id, user_id)"
                    " VALUES (?, ?)",
                    (group_id, user_id),
                )
    elif action == "remove":
        user_id = request.form.get("user_id", type=int)
        db.execute(
            "DELETE FROM perm_group_members WHERE group_id = ? AND user_id = ?",
            (group_id, user_id),
        )
    db.commit()
    return redirect(url_for("groups.index"))
