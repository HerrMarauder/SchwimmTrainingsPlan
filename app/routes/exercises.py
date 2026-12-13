from flask import Blueprint, g, redirect, render_template, request, url_for

from ..auth import login_required, role_required
from ..db import get_db
from ..helpers import media_with_materials, set_exercise_tags, tags_for_exercise

bp = Blueprint("exercises", __name__, url_prefix="/exercises")


def _material_catalog(db):
    # Alle Materialien des Katalogs (für die Datalist-Auswahl im Formular)
    return db.execute(
        "SELECT id, name, description FROM materials ORDER BY name COLLATE NOCASE"
    ).fetchall()


def _materials_for(db, exercise_id):
    """Materialpositionen einer Übung (Katalogname + Menge pro Teilnehmer/Bahn)."""
    return db.execute(
        "SELECT em.*, COALESCE(m.name, em.name) AS display_name,"
        " COALESCE(m.description, '') AS description"
        " FROM exercise_materials em"
        " LEFT JOIN materials m ON m.id = em.material_id"
        " WHERE em.exercise_id = ? ORDER BY em.position, em.id",
        (exercise_id,),
    ).fetchall()


@bp.route("/")
@login_required
def index():
    db = get_db()
    search = request.args.get("q", "").strip()
    category_id = request.args.get("category", type=int)
    tag = request.args.get("tag", "").strip()
    tab = request.args.get("tab", "katalog")
    scope = request.args.get("scope", "").strip()
    if scope not in ("praxis", "theorie", "beides"):
        scope = ""

    # "Nicht katalogisiert": Planzeilen ohne exercise_id, gruppiert nach
    # Inhalt, damit der Nutzer sie einmal geordnet in den Katalog übernehmen kann
    unassigned = db.execute(
        "SELECT MIN(pi.id) AS first_id, pi.title, pi.content, pi.location,"
        " pi.media, pi.remarks, COUNT(*) AS cnt"
        " FROM plan_items pi"
        " WHERE pi.exercise_id IS NULL AND (pi.title != '' OR pi.content != '')"
        " GROUP BY pi.title, pi.content, pi.location, pi.media, pi.remarks"
        " ORDER BY pi.title COLLATE NOCASE"
    ).fetchall()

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
    # Bereichsfilter: Theorie/Praxis getrennt arbeitbar
    if scope == "beides":
        conditions.append("e.scope = 'beides'")
    elif scope:
        conditions.append("e.scope IN (?, 'beides')")
        params.append(scope)
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY e.title COLLATE NOCASE"
    # Medien-Spalte im Katalog inkl. Materialkurzfassung (wie in Plan/Exporten)
    exercises = [
        {**dict(row), "media": media_with_materials(db, row["media"], row["id"])}
        for row in db.execute(query, params).fetchall()
    ]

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
        current_scope=scope,
        tab=tab,
        unassigned=unassigned,
    )


@bp.route("/new", methods=["GET", "POST"])
@role_required("trainer")
def create():
    db = get_db()
    if request.method == "POST":
        return _save(db, None)
    categories = db.execute("SELECT * FROM categories ORDER BY name").fetchall()
    from_item = request.args.get("from_item", type=int)
    prefill = None
    if from_item:
        row = db.execute(
            "SELECT title, content, location, media, remarks, laps, distance_m"
            " FROM plan_items WHERE id = ?",
            (from_item,),
        ).fetchone()
        if row is not None:
            prefill = {"title": row["title"], "content": row["content"],
                       "location": row["location"], "media": row["media"],
                       "remarks": row["remarks"], "laps": row["laps"],
                       "distance_m": row["distance_m"], "category_id": None}
    return render_template(
        "exercise_form.html",
        exercise=prefill,
        categories=categories,
        tags="",
        materials=[],
        material_catalog=_material_catalog(db),
        from_item=from_item if prefill is not None else None,
    )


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
        materials=_materials_for(db, exercise_id),
        material_catalog=_material_catalog(db),
        from_item=None,
    )


def _parse_number(raw, integer=False):
    raw = (raw or "").strip().replace(",", ".")
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    if value < 0:
        return None
    return int(round(value)) if integer else value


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
    scope = request.form.get("scope", "praxis").strip()
    if scope not in ("praxis", "theorie", "beides"):
        scope = "praxis"
    values = (
        title,
        request.form.get("content", "").strip(),
        request.form.get("location", "").strip(),
        request.form.get("media", "").strip(),
        request.form.get("remarks", "").strip(),
        category_id,
        scope,
        _parse_number(request.form.get("laps"), integer=True),
        _parse_number(request.form.get("distance_m")),
    )
    if exercise_id is None:
        cur = db.execute(
            "INSERT INTO exercises (title, content, location, media, remarks,"
            " category_id, scope, laps, distance_m, created_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*values, g.user["id"]),
        )
        exercise_id = cur.lastrowid
    else:
        db.execute(
            "UPDATE exercises SET title = ?, content = ?, location = ?, media = ?,"
            " remarks = ?, category_id = ?, scope = ?, laps = ?, distance_m = ?,"
            " updated_at = datetime('now') WHERE id = ?",
            (*values, exercise_id),
        )
    # Materialliste komplett ersetzen (einfachstes Modell für freie Listen)
    db.execute("DELETE FROM exercise_materials WHERE exercise_id = ?", (exercise_id,))
    position = 0
    for i in range(1, 50):
        name = request.form.get(f"mat_name_{i}", "").strip()
        if not name:
            continue
        per_participant = _parse_number(request.form.get(f"mat_per_participant_{i}")) or 0
        per_lane = _parse_number(request.form.get(f"mat_per_lane_{i}")) or 0
        # Material im Katalog finden oder (bei Freitext) neu anlegen
        row = db.execute(
            "SELECT id FROM materials WHERE name = ? COLLATE NOCASE", (name,)
        ).fetchone()
        material_id = (
            row["id"]
            if row
            else db.execute(
                "INSERT INTO materials (name) VALUES (?)", (name,)
            ).lastrowid
        )
        db.execute(
            "INSERT INTO exercise_materials (exercise_id, material_id, name,"
            " per_participant, per_lane, position) VALUES (?, ?, ?, ?, ?, ?)",
            (exercise_id, material_id, name, per_participant, per_lane, position),
        )
        position += 1
    set_exercise_tags(db, exercise_id, request.form.get("tags", ""))

    # Nach Übernahme aus dem "Nicht katalogisiert"-Reiter: alle Planzeilen
    # mit gleichem Titel/Inhalt auf die neue Katalog-Übung verknüpfen
    from_item = request.form.get("from_item", type=int)
    if exercise_id and from_item and request.form.get("link_items"):
        row = db.execute(
            "SELECT title, content FROM plan_items WHERE id = ?", (from_item,)
        ).fetchone()
        if row is not None:
            db.execute(
                "UPDATE plan_items SET exercise_id = ?"
                " WHERE exercise_id IS NULL AND title = ? AND content = ?",
                (exercise_id, row["title"], row["content"]),
            )
    db.commit()
    return redirect(url_for("exercises.index"))


@bp.route("/<int:exercise_id>/duplicate", methods=["POST"])
@role_required("trainer")
def duplicate(exercise_id: int):
    # Kataloguebung inkl. Tags und Materialanforderungen kopieren
    db = get_db()
    exercise = db.execute("SELECT * FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
    if exercise is None:
        return "Übung nicht gefunden.", 404
    new_id = db.execute(
        "INSERT INTO exercises (title, content, location, media, remarks,"
        " category_id, laps, distance_m, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (exercise["title"] + " (Kopie)", exercise["content"], exercise["location"],
         exercise["media"], exercise["remarks"], exercise["category_id"],
         exercise["laps"], exercise["distance_m"], g.user["id"]),
    ).lastrowid
    db.execute(
        "INSERT OR IGNORE INTO exercise_tags (exercise_id, tag_id)"
        " SELECT ?, tag_id FROM exercise_tags WHERE exercise_id = ?",
        (new_id, exercise_id),
    )
    db.execute(
        "INSERT INTO exercise_materials (exercise_id, material_id, name,"
        " per_participant, per_lane, position)"
        " SELECT ?, material_id, name, per_participant, per_lane, position"
        " FROM exercise_materials WHERE exercise_id = ?",
        (new_id, exercise_id),
    )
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
        "SELECT id, title, content, location, media, remarks, category_id, laps, distance_m"
        " FROM exercises WHERE id = ?",
        (exercise_id,),
    ).fetchone()
    if exercise is None:
        return {"error": "not found"}, 404
    data = dict(exercise)
    data["materials"] = [
        dict(m) for m in _materials_for(db, exercise_id)
    ]
    return data


@bp.route("/categories/new", methods=["POST"])
@role_required("trainer")
def new_category():
    db = get_db()
    name = request.form.get("name", "").strip()
    if name:
        db.execute("INSERT OR IGNORE INTO categories (name) VALUES (?)", (name,))
        db.commit()
    return redirect(url_for("exercises.index"))
