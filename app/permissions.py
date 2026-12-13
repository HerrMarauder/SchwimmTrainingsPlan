from flask import g, render_template

# Berechtigungsstufen: aufsteigend sortiert, at_least() vergleicht darueber
PERM_NONE = "none"
PERM_VIEW = "view"      # Ansehen im Web, ohne Export
PERM_EXPORT = "export"  # Ansehen + PDF/XLSX-Export
PERM_EDIT = "edit"
PERM_OWNER = "owner"

_PERM_ORDER = {
    PERM_NONE: 0, PERM_VIEW: 1, PERM_EXPORT: 2, PERM_EDIT: 3, PERM_OWNER: 4,
}

# Fuer SQL-MAX: numerischer Rang je Stufe
_PERM_RANK_SQL = (
    "CASE s.permission WHEN 'view' THEN 1 WHEN 'export' THEN 2"
    " WHEN 'edit' THEN 3 ELSE 0 END"
)


def at_least(permission: str, minimum: str) -> bool:
    return _PERM_ORDER.get(permission, 0) >= _PERM_ORDER.get(minimum, 99)


def visible_courses_filter(user=None):
    """SQL-Bedingung fuer alle Kurse, die der Nutzer sehen darf.
    Wird von der Kurse-Seite UND dem Offline-Manifest genutzt, damit beide
    Ansichten nie auseinanderlaufen. Leere Bedingung = alles sichtbar."""
    user = user if user is not None else g.get("user")
    if user is None:
        return "1 = 0", []
    if user["role"] in ("admin", "kursadmin"):
        return "", []
    # Sichtbar bei direkter Freigabe, Gruppenfreigabe oder globaler Freigabe
    return (
        "(c.owner_id = ? OR EXISTS (SELECT 1 FROM course_shares s"
        " WHERE s.course_id = c.id AND (s.user_id = ? OR s.user_id IS NULL))"
        " OR EXISTS (SELECT 1 FROM course_group_shares s"
        " JOIN perm_group_members m ON m.group_id = s.group_id"
        " WHERE s.course_id = c.id AND m.user_id = ?))"
    ), [user["id"], user["id"], user["id"]]


def course_permission(db, course, user=None) -> str:
    user = user if user is not None else g.get("user")
    if user is None or course is None:
        return PERM_NONE
    if user["role"] == "admin":
        return PERM_OWNER
    if course["owner_id"] is not None and course["owner_id"] == user["id"]:
        return PERM_OWNER
    if user["role"] == "kursadmin":
        return PERM_EDIT
    uid = user["id"]
    # Hoechste Stufe aus direkter Freigabe, Gruppenfreigaben und globaler
    # Freigabe gewinnt (Rang via CASE, MAX ueber alle Quellen)
    row = db.execute(
        "SELECT MAX(" + _PERM_RANK_SQL + ") AS rank FROM ("
        " SELECT permission FROM course_shares WHERE course_id = ? AND user_id = ?"
        " UNION ALL"
        " SELECT permission FROM course_shares WHERE course_id = ? AND user_id IS NULL"
        " UNION ALL"
        " SELECT s.permission FROM course_group_shares s"
        " JOIN perm_group_members m ON m.group_id = s.group_id"
        " WHERE s.course_id = ? AND m.user_id = ?) s",
        (course["id"], uid, course["id"], course["id"], uid),
    ).fetchone()
    rank = row["rank"] if row and row["rank"] else 0
    return {1: PERM_VIEW, 2: PERM_EXPORT, 3: PERM_EDIT}.get(rank, PERM_NONE)


def can_manage_shares(course, user=None) -> bool:
    user = user if user is not None else g.get("user")
    if user is None or course is None:
        return False
    return (
        user["role"] == "admin"
        or (course["owner_id"] is not None and course["owner_id"] == user["id"])
    )


def _error_page(title: str, message: str, status: int):
    # Fehler als fertige Seite zurueckgeben; Aufrufer koennen den Wert
    # direkt mit `return error` verwenden (Flask akzeptiert (Response, Status)).
    return render_template("error.html", title=title, message=message), status


def _not_found(message: str):
    return _error_page("Nicht gefunden", message, 404)


def _forbidden(message: str):
    return _error_page("Zugriff verweigert", message, 403)


def load_course(db, course_id, minimum: str = PERM_VIEW):
    course = db.execute(
        "SELECT c.*, f.name AS folder_name, u.username AS owner_name"
        " FROM courses c"
        " LEFT JOIN folders f ON f.id = c.folder_id"
        " LEFT JOIN users u ON u.id = c.owner_id"
        " WHERE c.id = ?",
        (course_id,),
    ).fetchone()
    if course is None:
        return None, _not_found("Kurs nicht gefunden.")
    if not at_least(course_permission(db, course), minimum):
        return None, _forbidden("Du hast keine Berechtigung, diesen Kurs zu öffnen.")
    return course, None


def load_plan(db, plan_id, minimum: str = PERM_VIEW):
    """Liefert (Plan, None) bei Erfolg, sonst (None, Fehlerseite).
    Berechtigung gilt kursweit: der Plan erbt die Kurs-Freigabe."""
    plan = db.execute(
        "SELECT p.*, c.title AS course_title, c.course_year AS course_year,"
        " c.owner_id AS course_owner_id"
        " FROM training_plans p JOIN courses c ON c.id = p.course_id"
        " WHERE p.id = ?",
        (plan_id,),
    ).fetchone()
    if plan is None:
        return None, _not_found("Plan nicht gefunden.")
    course = db.execute(
        "SELECT id, owner_id FROM courses WHERE id = ?", (plan["course_id"],)
    ).fetchone()
    if not at_least(course_permission(db, course), minimum):
        return None, _forbidden("Du hast keine Berechtigung, diesen Plan zu öffnen.")
    return plan, None
