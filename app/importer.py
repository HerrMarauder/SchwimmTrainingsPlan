import json
import math

from .exports.data import FORMAT, VERSION


class DataImportError(ValueError):
    pass


def parse_document(raw, expected_kind):
    try:
        document = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise DataImportError("Die Datei enthält kein gültiges JSON.") from exc
    if not isinstance(document, dict):
        raise DataImportError("Das JSON-Dokument muss ein Objekt sein.")
    if document.get("format") != FORMAT or document.get("version") != VERSION:
        raise DataImportError("Das Dateiformat oder die Version wird nicht unterstützt.")
    if document.get("kind") != expected_kind:
        raise DataImportError(f"Erwartet wird ein Export vom Typ '{expected_kind}'.")
    data = document.get("data")
    if not isinstance(data, dict):
        raise DataImportError("Das Dokument enthält keine gültigen Daten.")
    for key, value in data.items():
        if not isinstance(value, list):
            raise DataImportError(f"Der Datenbereich '{key}' muss eine Liste sein.")
        if any(not isinstance(row, dict) for row in value):
            raise DataImportError(f"Der Datenbereich '{key}' enthält ungültige Einträge.")
    return document


def import_document(db, document, user_id):
    return _Importer(db, user_id).run(document["data"])


def _key(value):
    return str(value)


def _text(record, field, default=""):
    value = record.get(field, default)
    if value is None:
        return ""
    if not isinstance(value, (str, int, float)):
        raise DataImportError(f"Feld '{field}' muss Text sein.")
    return str(value)


def _required_text(record, field):
    value = _text(record, field).strip()
    if not value:
        raise DataImportError(f"Feld '{field}' ist erforderlich.")
    return value


def _number(record, field, default=None, integer=False):
    value = record.get(field)
    if value is None or value == "":
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise DataImportError(f"Feld '{field}' muss eine Zahl sein.")
    try:
        number = float(str(value).replace(",", "."))
    except ValueError as exc:
        raise DataImportError(f"Feld '{field}' muss eine Zahl sein.") from exc
    if not math.isfinite(number) or number < 0:
        raise DataImportError(f"Feld '{field}' muss eine endliche, nicht negative Zahl sein.")
    return int(round(number)) if integer else number


class _Importer:
    def __init__(self, db, user_id):
        self.db = db
        self.user_id = user_id
        self.folders = {}
        self.categories = {}
        self.materials = {}
        self.tags = {}
        self.exercises = {}
        self.courses = {}
        self.plans = {}
        self.new_course_ids = []
        self.counts = {
            "courses": 0, "plans": 0, "items": 0, "exercises": 0,
            "materials": 0, "folders": 0,
        }

    def run(self, data):
        self._import_folders(data.get("folders", []))
        self._import_categories(data.get("categories", []))
        self._import_materials(data.get("materials", []))
        self._import_tags(data.get("tags", []))
        self._import_exercises(data.get("exercises", []))
        self._import_exercise_materials(data.get("exercise_materials", []))
        self._import_exercise_tags(data.get("exercise_tags", []))
        self._import_courses(data.get("courses", []))
        self._import_plans(data.get("training_plans", []))
        self._import_items(data.get("plan_items", []))
        self._import_plan_tags(data.get("plan_tags", []))
        self._import_course_units(data.get("course_units", []))
        self.counts["courses"] = len(self.new_course_ids)
        return {**self.counts, "course_ids": self.new_course_ids}

    def _import_folders(self, records):
        by_id = {_key(row["id"]): row for row in records if row.get("id") is not None}
        visiting = set()

        def import_one(row):
            old_id = _key(row["id"])
            if old_id in self.folders:
                return self.folders[old_id]
            if old_id in visiting:
                raise DataImportError("Der Ordnerbaum enthält einen Zyklus.")
            visiting.add(old_id)
            name = _required_text(row, "name")
            parent_id = None
            parent_old = row.get("parent_id")
            if parent_old is not None and _key(parent_old) in by_id:
                parent_id = import_one(by_id[_key(parent_old)])
            existing = self.db.execute(
                "SELECT id FROM folders WHERE name = ? AND parent_id IS ?",
                (name, parent_id),
            ).fetchone()
            if existing:
                new_id = existing["id"]
            else:
                new_id = self.db.execute(
                    "INSERT INTO folders (name, parent_id, created_by) VALUES (?, ?, ?)",
                    (name, parent_id, self.user_id),
                ).lastrowid
                self.counts["folders"] += 1
            visiting.remove(old_id)
            self.folders[old_id] = new_id
            return new_id

        for row in records:
            if row.get("id") is None:
                raise DataImportError("Ein Ordner hat keine ID.")
            import_one(row)

    def _import_categories(self, records):
        for row in records:
            if row.get("id") is None:
                raise DataImportError("Eine Kategorie hat keine ID.")
            name = _required_text(row, "name")
            existing = self.db.execute(
                "SELECT id FROM categories WHERE name = ? COLLATE NOCASE", (name,)
            ).fetchone()
            if existing:
                new_id = existing["id"]
            else:
                new_id = self.db.execute(
                    "INSERT INTO categories (name) VALUES (?)", (name,)
                ).lastrowid
            self.categories[_key(row["id"])] = new_id

    def _import_materials(self, records):
        for row in records:
            if row.get("id") is None:
                raise DataImportError("Ein Material hat keine ID.")
            name = _required_text(row, "name")
            description = _text(row, "description")
            consumable = 1 if row.get("is_consumable") else 0
            scope = _text(row, "scope", "praxis") or "praxis"
            if scope not in ("praxis", "theorie", "beides"):
                scope = "praxis"
            existing = self.db.execute(
                "SELECT id FROM materials WHERE name = ? COLLATE NOCASE", (name,)
            ).fetchone()
            if existing:
                new_id = existing["id"]
                self.db.execute(
                    "UPDATE materials SET description = ?, is_consumable = ?, scope = ? WHERE id = ?",
                    (description, consumable, scope, new_id),
                )
            else:
                new_id = self.db.execute(
                    "INSERT INTO materials (name, description, is_consumable, scope) VALUES (?, ?, ?, ?)",
                    (name, description, consumable, scope),
                ).lastrowid
                self.counts["materials"] += 1
            self.materials[_key(row["id"])] = new_id

    def _import_tags(self, records):
        for row in records:
            if row.get("id") is None:
                raise DataImportError("Ein Tag hat keine ID.")
            name = _required_text(row, "name")
            existing = self.db.execute(
                "SELECT id FROM tags WHERE name = ? COLLATE NOCASE", (name,)
            ).fetchone()
            if existing:
                new_id = existing["id"]
            else:
                new_id = self.db.execute(
                    "INSERT INTO tags (name) VALUES (?)", (name,)
                ).lastrowid
            self.tags[_key(row["id"])] = new_id

    def _import_exercises(self, records):
        for row in records:
            if row.get("id") is None:
                raise DataImportError("Eine Übung hat keine ID.")
            title = _required_text(row, "title")
            category_id = self._mapped(self.categories, row.get("category_id"))
            scope = _text(row, "scope", "praxis") or "praxis"
            if scope not in ("praxis", "theorie", "beides"):
                scope = "praxis"
            new_id = self.db.execute(
                "INSERT INTO exercises (title, content, location, media, remarks, category_id, scope, laps, distance_m, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    title, _text(row, "content"), _text(row, "location"),
                    _text(row, "media"), _text(row, "remarks"), category_id, scope,
                    _number(row, "laps", integer=True), _number(row, "distance_m"),
                    self.user_id,
                ),
            ).lastrowid
            self.exercises[_key(row["id"])] = new_id
            self.counts["exercises"] += 1

    def _import_exercise_materials(self, records):
        for row in records:
            exercise_id = self._mapped(self.exercises, row.get("exercise_id"))
            if exercise_id is None:
                raise DataImportError("Ein Materialeintrag verweist auf eine fehlende Übung.")
            name = _text(row, "name").strip()
            material_id = self._mapped(self.materials, row.get("material_id"))
            if material_id is None and name:
                material_id = self._material_by_name(name)
            if material_id is None:
                if not name:
                    raise DataImportError("Ein Materialeintrag hat keinen Namen.")
                material_id = self._material_by_name(name, create=True)
            if not name:
                name = self.db.execute(
                    "SELECT name FROM materials WHERE id = ?", (material_id,)
                ).fetchone()["name"]
            self.db.execute(
                "INSERT INTO exercise_materials (exercise_id, material_id, name, per_participant, per_lane, position) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    exercise_id, material_id, name,
                    _number(row, "per_participant", 0) or 0,
                    _number(row, "per_lane", 0) or 0,
                    _number(row, "position", 0, integer=True) or 0,
                ),
            )

    def _material_by_name(self, name, create=False):
        row = self.db.execute(
            "SELECT id FROM materials WHERE name = ? COLLATE NOCASE", (name,)
        ).fetchone()
        if row:
            return row["id"]
        if not create:
            return None
        new_id = self.db.execute(
            "INSERT INTO materials (name) VALUES (?)", (name,)
        ).lastrowid
        self.counts["materials"] += 1
        return new_id

    def _import_exercise_tags(self, records):
        for row in records:
            exercise_id = self._mapped(self.exercises, row.get("exercise_id"))
            tag_id = self._mapped(self.tags, row.get("tag_id"))
            if exercise_id is None or tag_id is None:
                raise DataImportError("Ein Übungs-Tag verweist auf einen fehlenden Datensatz.")
            self.db.execute(
                "INSERT OR IGNORE INTO exercise_tags (exercise_id, tag_id) VALUES (?, ?)",
                (exercise_id, tag_id),
            )

    def _import_courses(self, records):
        for row in records:
            if row.get("id") is None:
                raise DataImportError("Ein Kurs hat keine ID.")
            title = _required_text(row, "title")
            preference = _text(row, "le_preference", "both") or "both"
            if preference not in ("rounded", "exact", "both"):
                preference = "both"
            new_id = self.db.execute(
                "INSERT INTO courses (title, description, folder_id, weekday, course_time, course_year, le_minutes, lane_length, lanes, participants, trainers, le_preference, le_tolerance, created_by, owner_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    title, _text(row, "description"),
                    self._mapped(self.folders, row.get("folder_id")),
                    _text(row, "weekday"), _text(row, "course_time"),
                    _text(row, "course_year"),
                    _number(row, "le_minutes", 45, integer=True) or 45,
                    _number(row, "lane_length"), _number(row, "lanes", integer=True),
                    _number(row, "participants", integer=True),
                    _number(row, "trainers", integer=True), preference,
                    _number(row, "le_tolerance", 15),
                    self.user_id, self.user_id,
                ),
            ).lastrowid
            self.courses[_key(row["id"])] = new_id
            self.new_course_ids.append(new_id)

    def _import_plans(self, records):
        for row in records:
            if row.get("id") is None:
                raise DataImportError("Ein Trainingsplan hat keine ID.")
            course_id = self._mapped(self.courses, row.get("course_id"))
            if course_id is None:
                raise DataImportError("Ein Trainingsplan verweist auf einen fehlenden Kurs.")
            unit_type = _text(row, "unit_type", "praxis") or "praxis"
            if unit_type not in ("praxis", "theorie"):
                unit_type = "praxis"
            new_id = self.db.execute(
                "INSERT INTO training_plans (course_id, title, theme, plan_date, unit_type, total_duration, position, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    course_id, _required_text(row, "title"), _text(row, "theme"),
                    _text(row, "plan_date"), unit_type,
                    _number(row, "total_duration", 0, integer=True) or 0,
                    _number(row, "position", 0, integer=True) or 0, self.user_id,
                ),
            ).lastrowid
            self.plans[_key(row["id"])] = new_id
            self.counts["plans"] += 1

    def _import_items(self, records):
        for row in records:
            plan_id = self._mapped(self.plans, row.get("plan_id"))
            if plan_id is None:
                raise DataImportError("Eine Planzeile verweist auf einen fehlenden Trainingsplan.")
            exercise_id = self._mapped(self.exercises, row.get("exercise_id"))
            self.db.execute(
                "INSERT INTO plan_items (plan_id, exercise_id, position, duration_minutes, laps, distance_m, title, content, location, media, remarks) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    plan_id, exercise_id,
                    _number(row, "position", 0, integer=True) or 0,
                    _number(row, "duration_minutes", 0, integer=True) or 0,
                    _number(row, "laps", integer=True), _number(row, "distance_m"),
                    _text(row, "title"), _text(row, "content"), _text(row, "location"),
                    _text(row, "media"), _text(row, "remarks"),
                ),
            )
            self.counts["items"] += 1

    def _import_plan_tags(self, records):
        for row in records:
            plan_id = self._mapped(self.plans, row.get("plan_id"))
            tag_id = self._mapped(self.tags, row.get("tag_id"))
            if plan_id is None or tag_id is None:
                raise DataImportError("Ein Plan-Tag verweist auf einen fehlenden Datensatz.")
            self.db.execute(
                "INSERT OR IGNORE INTO plan_tags (plan_id, tag_id) VALUES (?, ?)",
                (plan_id, tag_id),
            )

    def _import_course_units(self, records):
        for row in records:
            course_id = self._mapped(self.courses, row.get("course_id"))
            if course_id is None:
                raise DataImportError("Eine alte Kurs-Einheit verweist auf einen fehlenden Kurs.")
            self.db.execute(
                "INSERT INTO course_units (course_id, position, topic, duration_minutes, notes) VALUES (?, ?, ?, ?, ?)",
                (
                    course_id, _number(row, "position", 0, integer=True) or 0,
                    _required_text(row, "topic"),
                    _number(row, "duration_minutes", 45, integer=True) or 45,
                    _text(row, "notes"),
                ),
            )

    @staticmethod
    def _mapped(mapping, old_id):
        if old_id is None:
            return None
        return mapping.get(_key(old_id))
