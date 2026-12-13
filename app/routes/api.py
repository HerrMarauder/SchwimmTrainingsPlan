import json

from flask import Blueprint, g, request

from ..auth import login_required
from ..db import get_db
from ..helpers import set_plan_tags
from ..permissions import PERM_EDIT, load_plan, visible_courses_filter

bp = Blueprint("api", __name__, url_prefix="/api")

META_FIELDS = ("title", "theme", "plan_date")
ITEM_FIELD_COLS = {
    "title": "title",
    "content": "content",
    "location": "location",
    "media": "media",
    "remarks": "remarks",
    "duration": "duration_minutes",
    "laps": "laps",
    "distance": "distance_m",
    "exercise": "exercise_id",
}


@bp.route("/offline-manifest")
@login_required
def offline_manifest():
    """Liste aller sichtbaren Kurse/Plaene fuer den PWA-Sync-Button.
    Nutzt dieselbe Sichtbarkeitslogik wie die Kurse-Seite."""
    db = get_db()
    cond, params = visible_courses_filter()
    where = f" WHERE {cond}" if cond else ""
    plans = db.execute(
        "SELECT p.id, p.title, c.title AS course"
        " FROM training_plans p JOIN courses c ON c.id = p.course_id" + where,
        params,
    ).fetchall()
    courses = db.execute(
        "SELECT c.id, c.title FROM courses c" + where,
        params,
    ).fetchall()
    return {
        "plans": [
            {
                "id": r["id"],
                "title": r["title"],
                "course": r["course"],
                "url": f"/plans/{r['id']}",
                "edit_url": f"/plans/{r['id']}/edit",
            }
            for r in plans
        ],
        "courses": [
            {"id": r["id"], "title": r["title"], "url": f"/courses/{r['id']}"}
            for r in courses
        ],
    }


@bp.route("/plans/<int:plan_id>/sync", methods=["POST"])
@login_required
def sync_plan(plan_id: int):
    """Op-basiertes Merging fuer Offline-Aenderungen.
    Jede Aenderung traegt den Basiswert mit (base/value): weicht der
    Server-Wert vom Basiswert ab, hat jemand anderes gleichzeitig geaendert
    -> Konflikt. Die Offline-Aenderung gewinnt (wird trotzdem angewendet)."""
    db = get_db()
    plan, error = load_plan(db, plan_id, PERM_EDIT)
    if error:
        return error
    try:
        ops = json.loads(request.form.get("ops", "") or "{}")
    except ValueError:
        return {"ok": False, "error": "Ungültige Daten."}, 400
    if not isinstance(ops, dict):
        return {"ok": False, "error": "Ungültige Daten."}, 400

    stats = {"applied": 0, "added": 0, "deleted": 0, "conflicts": 0, "errors": 0}

    def _differs(current, base, col):
        # Zahlenfelder numerisch vergleichen ("100.0" == "100.00"),
        # damit Formatierungsdifferenzen keine Scheinkonflikte ausloesen
        current = "" if current is None else str(current)
        base = "" if base is None else str(base)
        if current == base:
            return False
        if col in ("duration_minutes", "laps", "distance_m"):
            try:
                return abs(float(current or 0) - float(base or 0)) >= 1e-9
            except (TypeError, ValueError):
                return True
        return True

    meta = ops.get("meta") or {}
    updates = {}
    for key in META_FIELDS:
        payload = meta.get(key)
        if not isinstance(payload, dict) or "value" not in payload:
            continue
        value = str(payload.get("value") or "").strip()
        base = str(payload.get("base") or "")
        if not value:
            continue
        row = db.execute(
            f"SELECT {key} FROM training_plans WHERE id = ?", (plan_id,)
        ).fetchone()
        if row is None:
            stats["errors"] += 1
            continue
        if (row[key] or "") != base:
            stats["conflicts"] += 1
        updates[key] = value
    if updates:
        assignments = ", ".join(f"{key} = ?" for key in updates)
        db.execute(
            f"UPDATE training_plans SET {assignments},"
            " updated_at = datetime('now') WHERE id = ?",
            (*updates.values(), plan_id),
        )
        stats["applied"] += len(updates)

    for item_id in ops.get("item_delete") or []:
        cur = db.execute(
            "DELETE FROM plan_items WHERE id = ? AND plan_id = ?",
            (item_id, plan_id),
        )
        if cur.rowcount:
            stats["deleted"] += 1
        else:
            stats["errors"] += 1

    for op in ops.get("item_set") or []:
        if not isinstance(op, dict) or "id" not in op:
            stats["errors"] += 1
            continue
        row = db.execute(
            "SELECT * FROM plan_items WHERE id = ? AND plan_id = ?",
            (op["id"], plan_id),
        ).fetchone()
        if row is None:
            stats["errors"] += 1
            continue
        assignments = {}
        fields = op.get("fields") or {}
        for field, payload in fields.items():
            col = ITEM_FIELD_COLS.get(field)
            if col is None or not isinstance(payload, dict):
                continue
            current = row[col]
            base = str(payload.get("base") or "")
            if _differs(current, base, col):
                stats["conflicts"] += 1
            value = payload.get("value")
            if col == "duration_minutes":
                try:
                    value = int(value or 0)
                except (TypeError, ValueError):
                    value = 0
            elif col == "laps":
                try:
                    raw = str(value or "").strip().replace(",", ".")
                    value = int(float(raw)) if raw else None
                except (TypeError, ValueError):
                    value = None
            elif col == "distance_m":
                try:
                    raw = str(value or "").strip().replace(",", ".")
                    value = float(raw) if raw else None
                except (TypeError, ValueError):
                    value = None
            elif col == "exercise_id":
                value = int(value) if str(value or "").strip().isdigit() else None
            else:
                value = str(value or "")
            assignments[col] = value
        if assignments:
            sets = ", ".join(f"{col} = ?" for col in assignments)
            db.execute(
                f"UPDATE plan_items SET {sets} WHERE id = ?",
                (*assignments.values(), op["id"]),
            )
            stats["applied"] += len(assignments)

    for op in ops.get("item_add") or []:
        if not isinstance(op, dict):
            stats["errors"] += 1
            continue
        title = str(op.get("title") or "")
        content = str(op.get("content") or "")
        if not title and not content:
            continue
        exercise = op.get("exercise")
        exercise_id = (
            int(exercise) if str(exercise or "").strip().isdigit() else None
        )
        try:
            duration = int(op.get("duration") or 0)
        except (TypeError, ValueError):
            duration = 0
        laps_raw = str(op.get("laps") or "").strip().replace(",", ".")
        try:
            laps = int(float(laps_raw)) if laps_raw else None
        except (TypeError, ValueError):
            laps = None
        distance_raw = str(op.get("distance") or "").strip().replace(",", ".")
        try:
            distance = float(distance_raw) if distance_raw else None
        except (TypeError, ValueError):
            distance = None
        nxt = db.execute(
            "SELECT COALESCE(MAX(position), -1) + 1 AS p FROM plan_items"
            " WHERE plan_id = ?",
            (plan_id,),
        ).fetchone()["p"]
        db.execute(
            "INSERT INTO plan_items (plan_id, exercise_id, position,"
            " duration_minutes, laps, distance_m, title, content, location,"
            " media, remarks)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                plan_id,
                exercise_id,
                nxt,
                duration,
                laps,
                distance,
                title,
                content,
                str(op.get("location") or ""),
                str(op.get("media") or ""),
                str(op.get("remarks") or ""),
            ),
        )
        stats["added"] += 1

    if ops.get("tags") is not None:
        set_plan_tags(db, plan_id, str(ops.get("tags")))
        stats["applied"] += 1

    db.commit()
    return {"ok": True, **stats}
