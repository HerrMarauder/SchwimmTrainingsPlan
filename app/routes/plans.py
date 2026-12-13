import json
import math

from flask import Blueprint, Response, g, redirect, render_template, request, url_for

from ..auth import login_required
from ..db import get_db
from ..exports.pdf import render_course_pdf, render_plan_pdf
from ..exports.png import PNG_MIMETYPE, pdf_to_png
from ..helpers import (
    format_le,
    le_deviation_pct,
    le_exact,
    le_rounded,
    media_with_materials,
    set_plan_tags,
    tags_for_plan,
)
from ..permissions import (
    PERM_EDIT,
    PERM_EXPORT,
    PERM_OWNER,
    PERM_VIEW,
    at_least,
    course_permission,
    load_course,
    load_plan,
)

bp = Blueprint("plans", __name__)

UNIT_TYPES = ("praxis", "theorie")


def _unit_type_from_form(default="praxis"):
    # Einheitstyp aus Formular/Query; unbekannte Werte fallen auf Praxis zurueck
    value = (request.form.get("unit_type") or request.args.get("type") or default).strip()
    return value if value in UNIT_TYPES else "praxis"


def _scope_condition(unit_type: str) -> str:
    # Katalogfilter: Theorie-Einheiten sehen nur Theorie-/Beides-UEbungen
    return "scope IN ('theorie','beides')" if unit_type == "theorie" else "scope IN ('praxis','beides')"


def _scope_exercises(db, unit_type, plan_id=None):
    # Katalogauswahl passend zum Einheitstyp; bereits verknuepfte UEbungen bleiben sichtbar
    where = _scope_condition(unit_type)
    params = []
    if plan_id:
        where = (f"({where} OR id IN (SELECT exercise_id FROM plan_items"
                 " WHERE plan_id = ? AND exercise_id IS NOT NULL))")
        params.append(plan_id)
    return db.execute(
        f"SELECT id, title, content, location, media, remarks, laps, distance_m, scope"
        f" FROM exercises WHERE {where} ORDER BY title COLLATE NOCASE",
        params,
    ).fetchall()


def _catalog_data(db, unit_type="praxis", plan_id=None):
    """Katalog fuer das Auswahl-Modal im Plan-Editor: alle Felder plus
    Materialnamen, als JSON-Map id -> Übung (clientseitiges Einfügen)."""
    data = {}
    where = _scope_condition(unit_type)
    params = []
    if plan_id:
        where = (f"({where} OR id IN (SELECT exercise_id FROM plan_items"
                 " WHERE plan_id = ? AND exercise_id IS NOT NULL))")
        params.append(plan_id)
    for row in db.execute(
        f"SELECT id, title, content, location, media, remarks, laps, distance_m, scope"
        f" FROM exercises WHERE {where} ORDER BY title COLLATE NOCASE",
        params,
    ).fetchall():
        mats = db.execute(
            "SELECT COALESCE(m.name, em.name) AS name"
            " FROM exercise_materials em LEFT JOIN materials m ON m.id = em.material_id"
            " WHERE em.exercise_id = ? ORDER BY em.position, em.id",
            (row["id"],),
        ).fetchall()
        entry = dict(row)
        entry["material_names"] = ", ".join(m["name"] for m in mats)
        data[str(row["id"])] = entry
    return json.dumps(data, ensure_ascii=False)


@bp.route("/courses/<int:course_id>/plans/new", methods=["GET", "POST"])
@login_required
def create(course_id: int):
    db = get_db()
    course, error = load_course(db, course_id, PERM_EDIT)
    if error:
        return error
    unit_type = _unit_type_from_form()
    if request.method == "POST":
        return _save_plan(db, course_id, None)
    # Vollständige Felder, damit das Katalog-Modal Details anzeigen kann
    return render_template(
        "plan_form.html", course=course, plan=None, items=[],
        exercises=_scope_exercises(db, unit_type),
        tags="", catalog_data=_catalog_data(db, unit_type),
        unit_type=unit_type,
    )


@bp.route("/plans/<int:plan_id>")
@login_required
def detail(plan_id: int):
    db = get_db()
    plan, error = load_plan(db, plan_id, PERM_VIEW)
    if error:
        return error
    items = db.execute(
        "SELECT i.*, e.title AS exercise_title FROM plan_items i"
        " LEFT JOIN exercises e ON e.id = i.exercise_id"
        " WHERE i.plan_id = ? ORDER BY i.position, i.id",
        (plan_id,),
    ).fetchall()
    # Webansicht wie Exporte: Materialkurzfassung in der Medien-Spalte
    items = [_as_dict_with_material_media(db, row) for row in items]
    total = sum(i["duration_minutes"] for i in items)
    course = db.execute(
        "SELECT * FROM courses WHERE id = ?", (plan["course_id"],)
    ).fetchone()
    can_edit = course_permission(db, course) in (PERM_EDIT, PERM_OWNER)

    le_exact_val = le_exact(total, course["le_minutes"])
    le_rounded_val = le_rounded(total, course["le_minutes"], course["le_tolerance"])
    # Materialbedarf: Uebungen laufen nacheinander, daher zaehlt bei Geraeten
    # nur der maximal gleichzeitige Bedarf; Verbrauchsmaterial wird komplett
    # summiert (jede Nutzung verbraucht neues Material)
    material_rows = db.execute(
        "SELECT COALESCE(m.name, em.name) AS name, em.per_participant, em.per_lane,"
        " COALESCE(m.is_consumable, 0) AS is_consumable, i.id AS item_id"
        " FROM plan_items i"
        " JOIN exercise_materials em ON em.exercise_id = i.exercise_id"
        " LEFT JOIN materials m ON m.id = em.material_id"
        " WHERE i.plan_id = ?",
        (plan_id,),
    ).fetchall()
    entries = {}
    for m in material_rows:
        entry = entries.setdefault(m["name"], {
            "consumable": bool(m["is_consumable"]),
            "per_item": {},
        })
        pp, pl = entry["per_item"].get(m["item_id"], (0.0, 0.0))
        entry["per_item"][m["item_id"]] = (
            pp + (m["per_participant"] or 0), pl + (m["per_lane"] or 0)
        )
    tn = course["participants"] or 0
    lanes = course["lanes"] or 0
    material_requirements = []
    for name in sorted(entries):
        entry = entries[name]
        if entry["consumable"]:
            total_pp = sum(pp for pp, _pl in entry["per_item"].values())
            total_pl = sum(pl for _pp, pl in entry["per_item"].values())
            needed = total_pp * tn + total_pl * lanes
            parts = []
            if tn:
                parts.append(f"{total_pp:g} × {tn} TN")
            if lanes:
                parts.append(f"{total_pl:g} × {lanes} Bahnen")
            basis = "Summe über alle Einheiten: " + ", ".join(parts) if parts else ""
        else:
            reqs = {
                iid: pp * tn + pl * lanes
                for iid, (pp, pl) in entry["per_item"].items()
            }
            best = max(reqs, key=lambda k: reqs[k])
            pp, pl = entry["per_item"][best]
            needed = reqs[best]
            parts = []
            if tn:
                parts.append(f"{pp:g} × {tn} TN")
            if lanes:
                parts.append(f"{pl:g} × {lanes} Bahnen")
            basis = "Max. gleichzeitig: " + ", ".join(parts) if parts else ""
        needed = round(needed, 2)
        material_requirements.append({
            "name": name,
            "consumable": entry["consumable"],
            "needed": int(needed) if needed == int(needed) else needed,
            "needed_str": f"{needed:g}".replace(".", ","),
            "basis": basis,
        })

    return render_template(
        "plan_detail.html", plan=plan, items=items, total=total,
        plan_number=_plan_number(db, plan), can_edit=can_edit,
        can_export=at_least(course_permission(db, course), PERM_EXPORT),
        course=course,
        le_exact=format_le(le_exact_val),
        le_rounded=le_rounded_val,
        le_deviation=le_deviation_pct(total, course["le_minutes"]),
        material_requirements=material_requirements,
        # Pfeile in der Ansicht bleiben in der Ansicht (Ziel = Detailseite)
        plan_nav=_plan_nav(db, plan_id, plan["course_id"]),
    )


@bp.route("/plans/<int:plan_id>/train")
@login_required
def train(plan_id: int):
    # Vollbild-Trainingsmodus: fuehrt Schritt fuer Schritt durch den Plan
    db = get_db()
    plan, error = load_plan(db, plan_id, PERM_VIEW)
    if error:
        return error
    rows = db.execute(
        "SELECT i.*, e.title AS exercise_title FROM plan_items i"
        " LEFT JOIN exercises e ON e.id = i.exercise_id"
        " WHERE i.plan_id = ? ORDER BY i.position, i.id",
        (plan_id,),
    ).fetchall()
    items = [_as_dict_with_material_media(db, row) for row in rows]
    course = db.execute(
        "SELECT * FROM courses WHERE id = ?", (plan["course_id"],)
    ).fetchone()
    total = sum(i["duration_minutes"] for i in items)
    return render_template(
        "training_mode.html", plan=plan, items=items, total=total, course=course,
    )


@bp.route("/plans/<int:plan_id>/edit", methods=["GET", "POST"])
@login_required
def edit(plan_id: int):
    db = get_db()
    plan, error = load_plan(db, plan_id, PERM_EDIT)
    if error:
        return error
    if request.method == "POST":
        return _save_plan(db, plan["course_id"], plan_id)
    items = db.execute(
        "SELECT * FROM plan_items WHERE plan_id = ? ORDER BY position, id",
        (plan_id,),
    ).fetchall()
    # Vollständige Felder, damit das Katalog-Modal Details anzeigen kann
    unit_type = plan["unit_type"] if plan["unit_type"] in UNIT_TYPES else "praxis"
    course_row = db.execute(
        "SELECT id, title, lane_length FROM courses WHERE id = ?",
        (plan["course_id"],),
    ).fetchone()
    return render_template(
        "plan_form.html",
        course=course_row,
        plan=plan,
        items=items,
        exercises=_scope_exercises(db, unit_type, plan_id),
        tags=tags_for_plan(db, plan_id),
        catalog_data=_catalog_data(db, unit_type, plan_id),
        plan_nav=_plan_nav(db, plan_id, plan["course_id"]),
        unit_type=unit_type,
    )


def _plan_nav(db, plan_id: int, course_id: int):
    # Einheiten-Navigation im Editor: vorheriger/naechster Plan im Kurs
    # (Kurs-Reihenfolge), plus Sprung zur ersten/letzten Einheit
    ids = [
        row["id"] for row in db.execute(
            "SELECT id FROM training_plans WHERE course_id = ? ORDER BY position, id",
            (course_id,),
        ).fetchall()
    ]
    if plan_id not in ids or len(ids) < 2:
        return None
    idx = ids.index(plan_id)
    return {
        "first": ids[0] if idx > 0 else None,
        "prev": ids[idx - 1] if idx > 0 else None,
        "next": ids[idx + 1] if idx < len(ids) - 1 else None,
        "last": ids[-1] if idx < len(ids) - 1 else None,
    }


def _save_plan(db, course_id, plan_id):
    course = db.execute(
        "SELECT lane_length FROM courses WHERE id = ?", (course_id,)
    ).fetchone()
    lane_length = course["lane_length"] if course else None

    def _laps_distance(i):
        # Nur ein Feld ausgefuellt -> Gegenwert anhand der Bahnenlaenge
        # des Kurses berechnen (Bahnen * Laenge = Strecke, bzw. umgekehrt)
        laps_raw = request.form.get(f"item_laps_{i}", "").strip().replace(",", ".")
        distance_raw = request.form.get(f"item_distance_{i}", "").strip().replace(",", ".")
        laps = int(float(laps_raw)) if laps_raw.replace(".", "", 1).isdigit() and float(laps_raw) >= 0 else None
        try:
            distance = float(distance_raw) if distance_raw else None
            if distance is not None and distance < 0:
                distance = None
        except ValueError:
            distance = None
        if lane_length and laps is not None and distance is None:
            distance = round(laps * lane_length, 2)
        elif lane_length and distance is not None and laps is None:
            laps = round(distance / lane_length)
        return laps, distance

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
            "INSERT INTO training_plans (title, theme, plan_date, course_id, position, unit_type, created_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (*values, nxt, _unit_type_from_form(), g.user["id"]),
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
        laps, distance = _laps_distance(i)
        db.execute(
            "INSERT INTO plan_items (plan_id, exercise_id, position, duration_minutes,"
            " laps, distance_m, title, content, location, media, remarks)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                plan_id,
                exercise_id,
                position,
                duration,
                laps,
                distance,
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
    # Nav-Button im Editor: speichern und direkt zur Zieleinheit wechseln
    nav_target = request.form.get("nav_target", "").strip()
    if nav_target.isdigit():
        row = db.execute(
            "SELECT id FROM training_plans WHERE id = ? AND course_id = ?",
            (int(nav_target), course_id),
        ).fetchone()
        if row:
            return redirect(url_for("plans.edit", plan_id=row["id"]))
    return redirect(url_for("plans.detail", plan_id=plan_id))


@bp.route("/plans/<int:plan_id>/duplicate", methods=["POST"])
@login_required
def duplicate(plan_id: int):
    # Trainingsplan im selben Kurs duplizieren, ans Ende sortiert
    db = get_db()
    plan, error = load_plan(db, plan_id, PERM_VIEW)
    if error:
        return error
    nxt = db.execute(
        "SELECT COALESCE(MAX(position), 0) + 1 AS p FROM training_plans WHERE course_id = ?",
        (plan["course_id"],),
    ).fetchone()["p"]
    new_id = db.execute(
        "INSERT INTO training_plans (course_id, title, theme, plan_date,"
        " total_duration, position, unit_type, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (plan["course_id"], plan["title"] + " (Kopie)", plan["theme"],
         plan["plan_date"], plan["total_duration"], nxt, plan["unit_type"], g.user["id"]),
    ).lastrowid
    db.execute(
        "INSERT INTO plan_items (plan_id, exercise_id, position, duration_minutes,"
        " laps, distance_m, title, content, location, media, remarks)"
        " SELECT ?, exercise_id, position, duration_minutes, laps, distance_m,"
        " title, content, location, media, remarks FROM plan_items WHERE plan_id = ?",
        (new_id, plan_id),
    )
    db.execute(
        "INSERT OR IGNORE INTO plan_tags (plan_id, tag_id)"
        " SELECT ?, tag_id FROM plan_tags WHERE plan_id = ?",
        (new_id, plan_id),
    )
    db.commit()
    return redirect(url_for("plans.detail", plan_id=new_id))


@bp.route("/plans/<int:plan_id>/delete", methods=["POST"])
@login_required
def delete(plan_id: int):
    db = get_db()
    plan, error = load_plan(db, plan_id, PERM_EDIT)
    if error:
        return error
    db.execute("DELETE FROM training_plans WHERE id = ?", (plan_id,))
    db.commit()
    return redirect(url_for("courses.detail", course_id=plan["course_id"]))


@bp.route("/courses/<int:course_id>/plans/reorder", methods=["POST"])
@login_required
def reorder(course_id: int):
    db = get_db()
    course, error = load_course(db, course_id, PERM_EDIT)
    if error:
        return error
    order = request.get_json(silent=True) or {}
    ids = order.get("order") or []
    if not isinstance(ids, list):
        return {"ok": False, "error": "Ungültige Daten."}, 400
    # Nur Pläne dieses Kurses berücksichtigen; Position = Reihenfolge im Request
    known = {
        row["id"]
        for row in db.execute(
            "SELECT id FROM training_plans WHERE course_id = ?", (course_id,)
        ).fetchall()
    }
    position = 0
    for plan_id in ids:
        if isinstance(plan_id, int) and plan_id in known:
            db.execute(
                "UPDATE training_plans SET position = ?, updated_at = datetime('now')"
                " WHERE id = ? AND course_id = ?",
                (position, plan_id, course_id),
            )
            position += 1
    db.commit()
    return {"ok": True, "updated": position}


def _plan_number(db, plan) -> int:
    rows = db.execute(
        "SELECT id FROM training_plans WHERE course_id = ? ORDER BY position, id",
        (plan["course_id"],),
    ).fetchall()
    for idx, row in enumerate(rows, start=1):
        if row["id"] == plan["id"]:
            return idx
    return 1


def _item_media_with_materials(db, row):
    # Kurzfassung der Materialanforderung an die Medien-Spalte haengen,
    # damit Exporte den Bedarf direkt in der Tabellenzeile zeigen
    if not row["exercise_id"]:
        return (row["media"] or "").strip()
    return media_with_materials(db, row["media"], row["exercise_id"])


def _as_dict_with_material_media(db, row):
    # Zeile als dict mit Medien-Spalte inkl. Materialkurzfassung
    item = dict(row)
    item["media"] = _item_media_with_materials(db, row)
    return item


def _export_items(db, plan_id: int):
    # Zeilen fuer Exporte: Medien-Spalte um Materialkurzfassung ergaenzen
    rows = db.execute(
        "SELECT i.*, e.title AS exercise_title FROM plan_items i"
        " LEFT JOIN exercises e ON e.id = i.exercise_id"
        " WHERE i.plan_id = ? ORDER BY i.position, i.id",
        (plan_id,),
    ).fetchall()
    return [_as_dict_with_material_media(db, row) for row in rows]


def _le_labels(db, course_id: int, le_minutes):
    # Abgedeckte Lerneinheiten je Plan (in Kurs-Reihenfolge) aus den
    # kumulierten Minuten: z. B. "Lerneinheit 1 bis 2" bzw. kurz "1 bis 2"
    if not le_minutes or le_minutes <= 0:
        le_minutes = 45
    rows = db.execute(
        "SELECT p.id, COALESCE(SUM(i.duration_minutes), 0) AS m"
        " FROM training_plans p LEFT JOIN plan_items i ON i.plan_id = p.id"
        " WHERE p.course_id = ? GROUP BY p.id ORDER BY p.position, p.id",
        (course_id,),
    ).fetchall()
    labels = {}
    cum = 0
    for row in rows:
        start = cum // le_minutes + 1
        end = max(start, math.ceil((cum + row["m"]) / le_minutes))
        if start == end:
            full, short = f"Lerneinheit {start}", str(start)
        else:
            full, short = f"Lerneinheit {start} bis {end}", f"{start}\u2013{end}"
        labels[row["id"]] = (full, short)
        cum += row["m"]
    return labels


def _plans_with_items(db, course_id, le_minutes=None):
    # Export-Datensätze: (plan, items, LE-Label voll, LE-Label kurz)
    plans = db.execute(
        "SELECT * FROM training_plans WHERE course_id = ? ORDER BY position, id",
        (course_id,),
    ).fetchall()
    labels = _le_labels(db, course_id, le_minutes)
    result = []
    for plan in plans:
        le_full, le_short = labels.get(plan["id"], ("", ""))
        result.append((plan, _export_items(db, plan["id"]), le_full, le_short))
    return result


def _course_footer(db, course_id: int, fallback_title: str = "") -> str:
    # Fusszeile: Kursname + Jahr(e) des Kurses
    course = db.execute(
        "SELECT title, course_year FROM courses WHERE id = ?", (course_id,)
    ).fetchone()
    title = course["title"] if course else fallback_title
    year = course["course_year"] if course else ""
    return " ".join(part for part in (title, year) if part)


def _safe_component(text: str) -> str:
    # Dateinamen-Bestandteil bereinigen: "/" -> "-", Leerzeichen -> "_"
    text = (text or "").strip().replace("/", "-")
    return "".join(
        c if c.isalnum() or c in "-_" else "_" if c.isspace() else "" for c in text
    )


def _export_filename(prefix: str, parts, ext: str) -> str:
    # Namensschema: Trainingsplan_KURS_JAHR_NAME bzw. Kursplan_NAME_JAHR
    comps = [prefix] + [_safe_component(p) for p in parts if (p or "").strip()]
    return "_".join(c for c in comps if c) + f".{ext}"


@bp.route("/plans/<int:plan_id>/export.pdf")
@login_required
def export_pdf(plan_id: int):
    db = get_db()
    plan, error = load_plan(db, plan_id, PERM_EXPORT)
    if error:
        return error
    course = db.execute(
        "SELECT le_minutes FROM courses WHERE id = ?", (plan["course_id"],)
    ).fetchone()
    labels = _le_labels(db, plan["course_id"], course["le_minutes"] if course else 45)
    le_full, _le_short = labels.get(plan["id"], ("", ""))
    items = _export_items(db, plan_id)
    pdf = render_plan_pdf(plan, items, le_full, _course_footer(db, plan["course_id"]))
    filename = _export_filename(
        "Trainingsplan", [plan["course_title"], plan["course_year"], plan["title"]], "pdf"
    )
    return Response(
        pdf,
        mimetype="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@bp.route("/plans/<int:plan_id>/export.png")
@login_required
def export_png(plan_id: int):
    # Bild-Export parallel zur PDF: PDF-Layout gerendert als PNG-Bild
    db = get_db()
    plan, error = load_plan(db, plan_id, PERM_EXPORT)
    if error:
        return error
    course = db.execute(
        "SELECT le_minutes FROM courses WHERE id = ?", (plan["course_id"],)
    ).fetchone()
    labels = _le_labels(db, plan["course_id"], course["le_minutes"] if course else 45)
    le_full, _le_short = labels.get(plan["id"], ("", ""))
    items = _export_items(db, plan_id)
    pdf = render_plan_pdf(plan, items, le_full, _course_footer(db, plan["course_id"]))
    data = pdf_to_png(pdf)
    filename = _export_filename(
        "Trainingsplan", [plan["course_title"], plan["course_year"], plan["title"]], "png"
    )
    return Response(
        data,
        mimetype=PNG_MIMETYPE,
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@bp.route("/courses/<int:course_id>/export.pdf")
@login_required
def export_course_pdf(course_id: int):
    db = get_db()
    course, error = load_course(db, course_id, PERM_EXPORT)
    if error:
        return error
    plans_with_items = _plans_with_items(db, course_id, course["le_minutes"])
    pdf = render_course_pdf(course, plans_with_items)
    filename = _export_filename("Kursplan", [course["title"], course["course_year"]], "pdf")
    return Response(
        pdf,
        mimetype="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@bp.route("/courses/<int:course_id>/export-selected", methods=["POST"])
@login_required
def export_selected(course_id: int):
    # Bulk-Export mit Teilauswahl: nur die per Checkbox gewaehlten Plaene;
    # ohne Auswahl wird der komplette Kurs exportiert
    db = get_db()
    course, error = load_course(db, course_id, PERM_EXPORT)
    if error:
        return error
    fmt = request.form.get("format", "pdf")
    if fmt not in ("pdf", "png"):
        fmt = "pdf"
    ids = {
        int(v) for v in request.form.getlist("plan_ids")
        if str(v).strip().isdigit()
    }
    all_plans = _plans_with_items(db, course_id, course["le_minutes"])
    selected = [(p, items, f, s) for (p, items, f, s) in all_plans if p["id"] in ids]
    if not selected:
        selected = all_plans
    safe = "".join(c if c.isalnum() or c in "-_ " else "" for c in course["title"]).strip()
    safe = safe.replace(" ", "_")[:60] or "kurs"
    if fmt == "pdf":
        data = render_course_pdf(course, selected)
        mimetype = "application/pdf"
    else:
        data = pdf_to_png(render_course_pdf(course, selected))
        mimetype = PNG_MIMETYPE
    filename = _export_filename("Kursplan", [course["title"], course["course_year"]], fmt)
    return Response(
        data,
        mimetype=mimetype,
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@bp.route("/courses/<int:course_id>/export.png")
@login_required
def export_course_png(course_id: int):
    # Kursplan als ein langes Bild (eine PDF-Seite unter der anderen)
    db = get_db()
    course, error = load_course(db, course_id, PERM_EXPORT)
    if error:
        return error
    plans_with_items = _plans_with_items(db, course_id, course["le_minutes"])
    pdf = render_course_pdf(course, plans_with_items)
    data = pdf_to_png(pdf)
    filename = _export_filename("Kursplan", [course["title"], course["course_year"]], "png")
    return Response(
        data,
        mimetype=PNG_MIMETYPE,
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
