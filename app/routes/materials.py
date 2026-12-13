from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..auth import role_required
from ..db import get_db

bp = Blueprint("materials", __name__, url_prefix="/materials")


@bp.route("/")
@role_required("trainer")
def index():
    db = get_db()
    materials = db.execute(
        "SELECT m.*,"
        " (SELECT COUNT(*) FROM exercise_materials em WHERE em.material_id = m.id) AS usage_count"
        " FROM materials m ORDER BY m.name COLLATE NOCASE"
    ).fetchall()
    return render_template("materials.html", materials=materials)


@bp.route("/new", methods=["POST"])
@role_required("trainer")
def create():
    db = get_db()
    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()
    if not name:
        flash("Name erforderlich.", "error")
    elif db.execute("SELECT 1 FROM materials WHERE name = ? COLLATE NOCASE", (name,)).fetchone():
        flash("Material existiert bereits.", "error")
    else:
        is_consumable = 1 if request.form.get("is_consumable") == "on" else 0
        db.execute(
            "INSERT INTO materials (name, description, is_consumable) VALUES (?, ?, ?)",
            (name, description, is_consumable),
        )
        db.commit()
    return redirect(url_for("materials.index"))


@bp.route("/<int:material_id>/edit", methods=["POST"])
@role_required("trainer")
def edit(material_id: int):
    db = get_db()
    row = db.execute("SELECT id FROM materials WHERE id = ?", (material_id,)).fetchone()
    if row is None:
        return "Material nicht gefunden.", 404
    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()
    if not name:
        flash("Name erforderlich.", "error")
    else:
        # Anzeigename in allen Verknuepfungen nachziehen (material_id ist verlaesslich)
        db.execute(
            "UPDATE exercise_materials SET name = ? WHERE material_id = ?",
            (name, material_id),
        )
        is_consumable = 1 if request.form.get("is_consumable") == "on" else 0
        db.execute(
            "UPDATE materials SET name = ?, description = ?, is_consumable = ? WHERE id = ?",
            (name, description, is_consumable, material_id),
        )
        db.commit()
    return redirect(url_for("materials.index"))


@bp.route("/<int:material_id>/delete", methods=["POST"])
@role_required("trainer")
def delete(material_id: int):
    db = get_db()
    row = db.execute("SELECT * FROM materials WHERE id = ?", (material_id,)).fetchone()
    if row is None:
        return "Material nicht gefunden.", 404
    usage = db.execute(
        "SELECT COUNT(*) AS c FROM exercise_materials WHERE material_id = ?",
        (material_id,),
    ).fetchone()["c"]
    if usage:
        flash(f"'{row['name']}' wird noch in {usage} Übung(en) verwendet.", "error")
    else:
        # Löschen nur wenn unbenutzt; Verknüpfungen wären sonst verloren
        db.execute("DELETE FROM materials WHERE id = ?", (material_id,))
        db.commit()
    return redirect(url_for("materials.index"))
