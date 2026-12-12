from flask import Blueprint, g, redirect, render_template, request, url_for

from ..auth import role_required
from ..db import get_db
from ..helpers import breadcrumb, folder_tree

bp = Blueprint("folders", __name__, url_prefix="/folders")


@bp.route("/")
@role_required("viewer")
def index():
    return redirect(url_for("courses.index"))


@bp.route("/new", methods=["GET", "POST"])
@role_required("trainer")
def create():
    db = get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        parent_id = request.form.get("parent_id") or None
        if name:
            db.execute(
                "INSERT INTO folders (name, parent_id, created_by) VALUES (?, ?, ?)",
                (name, parent_id, g.user["id"]),
            )
            db.commit()
            return redirect(url_for("courses.index"))
    parent_id = request.args.get("parent")
    crumbs = breadcrumb(db, parent_id) if parent_id else []
    return render_template("folder_form.html", crumbs=crumbs, parent_id=parent_id)


@bp.route("/<int:folder_id>/edit", methods=["GET", "POST"])
@role_required("trainer")
def edit(folder_id: int):
    db = get_db()
    folder = db.execute("SELECT * FROM folders WHERE id = ?", (folder_id,)).fetchone()
    if folder is None:
        return "Ordner nicht gefunden.", 404
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        parent_id = request.form.get("parent_id") or None
        if name and _no_cycle(db, folder_id, parent_id):
            db.execute(
                "UPDATE folders SET name = ?, parent_id = ? WHERE id = ?",
                (name, parent_id, folder_id),
            )
            db.commit()
        return redirect(url_for("courses.index"))
    folders = db.execute(
        "SELECT id, name, parent_id FROM folders WHERE id != ?", (folder_id,)
    ).fetchall()
    crumbs = breadcrumb(db, folder["parent_id"])
    return render_template(
        "folder_form.html", folder=folder, folders=folders, crumbs=crumbs
    )


def _no_cycle(db, folder_id: int, new_parent) -> bool:
    if new_parent is None:
        return True
    new_parent = int(new_parent)
    seen = set()
    current = new_parent
    while current is not None and current not in seen:
        if current == folder_id:
            return False
        seen.add(current)
        row = db.execute(
            "SELECT parent_id FROM folders WHERE id = ?", (current,)
        ).fetchone()
        current = row["parent_id"] if row else None
    return True


@bp.route("/<int:folder_id>/delete", methods=["POST"])
@role_required("trainer")
def delete(folder_id: int):
    db = get_db()
    folder = db.execute("SELECT * FROM folders WHERE id = ?", (folder_id,)).fetchone()
    if folder is None:
        return "Ordner nicht gefunden.", 404
    count = db.execute(
        "SELECT COUNT(*) AS c FROM courses WHERE folder_id = ?", (folder_id,)
    ).fetchone()["c"]
    children = db.execute(
        "SELECT COUNT(*) AS c FROM folders WHERE parent_id = ?", (folder_id,)
    ).fetchone()["c"]
    if count or children:
        return (
            "Ordner ist nicht leer. Bitte erst Unterordner bzw. Kurse verschieben oder löschen.",
            409,
        )
    db.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
    db.commit()
    return redirect(url_for("courses.index"))
