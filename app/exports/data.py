import json
from datetime import datetime, timezone

FORMAT = "schwimmplaner"
VERSION = 1

COURSE_FIELDS = (
    "id", "title", "description", "folder_id", "weekday", "course_time",
    "course_year", "le_minutes", "lane_length", "lanes", "participants",
    "trainers", "le_preference", "le_tolerance",
)
PLAN_FIELDS = (
    "id", "course_id", "title", "theme", "plan_date", "unit_type",
    "total_duration", "position",
)
ITEM_FIELDS = (
    "id", "plan_id", "exercise_id", "position", "duration_minutes", "laps",
    "distance_m", "title", "content", "location", "media", "remarks",
)
EXERCISE_FIELDS = (
    "id", "title", "content", "location", "media", "remarks", "category_id",
    "scope", "laps", "distance_m",
)
MATERIAL_FIELDS = ("id", "name", "description", "is_consumable", "scope")
EXERCISE_MATERIAL_FIELDS = (
    "id", "exercise_id", "material_id", "name", "per_participant", "per_lane",
    "position",
)


def _records(db, table, fields, where="", params=()):
    sql = f"SELECT {', '.join(fields)} FROM {table}"
    if where:
        sql += f" WHERE {where}"
    sql += " ORDER BY id" if "id" in fields else ""
    return [dict(row) for row in db.execute(sql, params).fetchall()]


def _in_clause(values):
    values = list(values)
    return ",".join("?" for _ in values), values


def _folder_ancestry(db, folder_id):
    rows = []
    seen = set()
    while folder_id is not None and folder_id not in seen:
        seen.add(folder_id)
        row = db.execute(
            "SELECT id, name, parent_id FROM folders WHERE id = ?", (folder_id,)
        ).fetchone()
        if row is None:
            break
        rows.append(dict(row))
        folder_id = row["parent_id"]
    rows.reverse()
    return rows


def _catalog_data(db, exercise_ids=(), tag_ids=(), all_records=False):
    if all_records:
        return {
            "categories": _records(db, "categories", ("id", "name")),
            "materials": _records(db, "materials", MATERIAL_FIELDS),
            "tags": _records(db, "tags", ("id", "name")),
            "exercises": _records(db, "exercises", EXERCISE_FIELDS),
            "exercise_materials": _records(
                db, "exercise_materials", EXERCISE_MATERIAL_FIELDS
            ),
            "exercise_tags": _records(
                db, "exercise_tags", ("exercise_id", "tag_id")
            ),
        }

    exercise_ids = list(exercise_ids)
    if not exercise_ids:
        exercises = []
        exercise_materials = []
        exercise_tags = []
    else:
        placeholders, params = _in_clause(exercise_ids)
        exercises = _records(
            db, "exercises", EXERCISE_FIELDS, f"id IN ({placeholders})", params
        )
        exercise_materials = _records(
            db, "exercise_materials", EXERCISE_MATERIAL_FIELDS,
            f"exercise_id IN ({placeholders})", params,
        )
        exercise_tags = _records(
            db, "exercise_tags", ("exercise_id", "tag_id"),
            f"exercise_id IN ({placeholders})", params,
        )

    category_ids = {row["category_id"] for row in exercises if row["category_id"]}
    material_ids = {
        row["material_id"] for row in exercise_materials if row["material_id"]
    }
    linked_tag_ids = {row["tag_id"] for row in exercise_tags}
    linked_tag_ids.update(tag_ids or ())

    categories = []
    if category_ids:
        placeholders, params = _in_clause(category_ids)
        categories = _records(
            db, "categories", ("id", "name"), f"id IN ({placeholders})", params
        )
    materials = []
    if material_ids:
        placeholders, params = _in_clause(material_ids)
        materials = _records(
            db, "materials", MATERIAL_FIELDS, f"id IN ({placeholders})", params
        )
    tags = []
    if linked_tag_ids:
        placeholders, params = _in_clause(linked_tag_ids)
        tags = _records(
            db, "tags", ("id", "name"), f"id IN ({placeholders})", params
        )
    return {
        "categories": categories,
        "materials": materials,
        "tags": tags,
        "exercises": exercises,
        "exercise_materials": exercise_materials,
        "exercise_tags": exercise_tags,
    }


def _document(kind, data):
    return {
        "format": FORMAT,
        "version": VERSION,
        "kind": kind,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "data": data,
    }


def course_document(db, course_id):
    course = db.execute(
        f"SELECT {', '.join(COURSE_FIELDS)} FROM courses WHERE id = ?", (course_id,)
    ).fetchone()
    if course is None:
        raise ValueError("Kurs nicht gefunden")
    plans = _records(
        db, "training_plans", PLAN_FIELDS, "course_id = ?", (course_id,)
    )
    plan_ids = [row["id"] for row in plans]
    if plan_ids:
        placeholders, params = _in_clause(plan_ids)
        items = _records(
            db, "plan_items", ITEM_FIELDS, f"plan_id IN ({placeholders})", params
        )
        plan_tags = _records(
            db, "plan_tags", ("plan_id", "tag_id"),
            f"plan_id IN ({placeholders})", params,
        )
    else:
        items = []
        plan_tags = []
    exercise_ids = {row["exercise_id"] for row in items if row["exercise_id"]}
    tag_ids = {row["tag_id"] for row in plan_tags}
    data = {
        "folders": _folder_ancestry(db, course["folder_id"]),
        **_catalog_data(db, exercise_ids, tag_ids),
        "courses": [dict(course)],
        "training_plans": plans,
        "plan_items": items,
        "plan_tags": plan_tags,
        "course_units": _records(
            db, "course_units",
            ("id", "course_id", "position", "topic", "duration_minutes", "notes"),
            "course_id = ?", (course_id,),
        ),
    }
    return _document("course", data)


def full_document(db):
    data = {
        "folders": _records(db, "folders", ("id", "name", "parent_id")),
        **_catalog_data(db, all_records=True),
        "courses": _records(db, "courses", COURSE_FIELDS),
        "training_plans": _records(db, "training_plans", PLAN_FIELDS),
        "plan_items": _records(db, "plan_items", ITEM_FIELDS),
        "plan_tags": _records(db, "plan_tags", ("plan_id", "tag_id")),
        "course_units": _records(
            db, "course_units",
            ("id", "course_id", "position", "topic", "duration_minutes", "notes"),
        ),
    }
    return _document("full", data)


def catalog_document(db):
    return _document("catalog", _catalog_data(db, all_records=True))


def dumps(document):
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"
