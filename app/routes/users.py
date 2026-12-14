from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from ..auth import hash_password, role_required, verify_password
from ..db import get_db

bp = Blueprint("users", __name__, url_prefix="/users")

ROLES = ("admin", "kursadmin", "trainer", "viewer")


@bp.route("/")
@role_required("admin")
def index():
    db = get_db()
    users = db.execute(
        "SELECT id, username, name, email, role, auth_source, active, created_at"
        " FROM users ORDER BY username COLLATE NOCASE"
    ).fetchall()
    return render_template("users.html", users=users, roles=ROLES)


@bp.route("/new", methods=["POST"])
@role_required("admin")
def create():
    db = get_db()
    username = request.form.get("username", "").strip()
    role = request.form.get("role", "viewer")
    password = request.form.get("password", "")
    if not username or len(password) < 8:
        return "Benutzername und Passwort (mind. 8 Zeichen) erforderlich.", 400
    if role not in ROLES:
        role = "viewer"
    exists = db.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone()
    if exists:
        return "Benutzername bereits vergeben.", 409
    db.execute(
        "INSERT INTO users (username, name, email, role, auth_source, password_hash)"
        " VALUES (?, ?, ?, ?, 'local', ?)",
        (
            username,
            request.form.get("name", "").strip(),
            request.form.get("email", "").strip(),
            role,
            hash_password(password),
        ),
    )
    db.commit()
    return redirect(url_for("users.index"))


@bp.route("/<int:user_id>/update", methods=["POST"])
@role_required("admin")
def update(user_id: int):
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        return "Nutzer nicht gefunden.", 404
    role = request.form.get("role", user["role"])
    if role not in ROLES:
        role = user["role"]
    active = 1 if request.form.get("active") == "on" else 0
    if user["id"] == g.user["id"]:
        # Eigener Account: Rolle und Status bleiben unveraenderlich (die
        # Aktive-Checkbox ist im Formular deaktiviert); Name/E-Mail/Passwort
        # werden trotzdem gespeichert statt den ganzen Update abzubrechen
        role = user["role"]
        active = user["active"]
    db.execute(
        "UPDATE users SET role = ?, active = ?, name = ?, email = ?,"
        " ip_rules_enabled = ? WHERE id = ?",
        (
            role,
            active,
            request.form.get("name", "").strip(),
            request.form.get("email", "").strip(),
            1 if request.form.get("ip_rules") == "on" else 0,
            user_id,
        ),
    )
    new_password = request.form.get("password", "")
    if new_password:
        if len(new_password) < 8:
            return "Passwort muss mindestens 8 Zeichen haben.", 400
        db.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(new_password), user_id),
        )
    db.commit()
    return redirect(url_for("users.index"))


@bp.route("/<int:user_id>/delete", methods=["POST"])
@role_required("admin")
def delete(user_id: int):
    if user_id == g.user["id"]:
        return "Eigener Account kann nicht gelöscht werden.", 400
    db = get_db()
    db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    db.execute("DELETE FROM users WHERE id = ?", (user_id,))
    db.commit()
    return redirect(url_for("users.index"))


@bp.route("/me/password", methods=["POST"])
@role_required("viewer")
def change_own_password():
    db = get_db()
    current = request.form.get("current_password", "")
    new = request.form.get("new_password", "")
    confirm = request.form.get("confirm_password", "")
    user = db.execute("SELECT * FROM users WHERE id = ?", (g.user["id"],)).fetchone()
    if user["auth_source"] == "oidc":
        flash("Passwortänderung über OIDC nicht möglich – bitte im Identity-Provider ändern.")
        return redirect(url_for("appearance.profile"))
    if not verify_password(current, user["password_hash"]):
        flash("Aktuelles Passwort ist falsch.")
        return redirect(url_for("appearance.profile"))
    if len(new) < 8:
        flash("Neues Passwort muss mindestens 8 Zeichen haben.")
        return redirect(url_for("appearance.profile"))
    if confirm and new != confirm:
        flash("Die neuen Passwörter stimmen nicht überein.")
        return redirect(url_for("appearance.profile"))
    db.execute(
        "UPDATE users SET password_hash = ? WHERE id = ?",
        (hash_password(new), user["id"]),
    )
    db.commit()
    flash("Passwort geändert.")
    return redirect(url_for("appearance.profile"))
