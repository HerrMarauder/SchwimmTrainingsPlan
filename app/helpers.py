from flask import g


def ensure_tags(db, tag_string: str) -> list[int]:
    names = [t.strip() for t in (tag_string or "").split(",") if t.strip()]
    ids = []
    for name in names:
        row = db.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
        if row:
            tag_id = row["id"]
        else:
            cur = db.execute("INSERT INTO tags (name) VALUES (?)", (name,))
            tag_id = cur.lastrowid
        ids.append(tag_id)
    return ids


def set_exercise_tags(db, exercise_id: int, tag_string: str):
    db.execute("DELETE FROM exercise_tags WHERE exercise_id = ?", (exercise_id,))
    for tag_id in ensure_tags(db, tag_string):
        db.execute(
            "INSERT OR IGNORE INTO exercise_tags (exercise_id, tag_id) VALUES (?, ?)",
            (exercise_id, tag_id),
        )


def set_plan_tags(db, plan_id: int, tag_string: str):
    db.execute("DELETE FROM plan_tags WHERE plan_id = ?", (plan_id,))
    for tag_id in ensure_tags(db, tag_string):
        db.execute(
            "INSERT OR IGNORE INTO plan_tags (plan_id, tag_id) VALUES (?, ?)",
            (plan_id, tag_id),
        )


def tags_for_exercise(db, exercise_id: int) -> str:
    rows = db.execute(
        "SELECT t.name FROM tags t JOIN exercise_tags et ON et.tag_id = t.id"
        " WHERE et.exercise_id = ? ORDER BY t.name",
        (exercise_id,),
    ).fetchall()
    return ", ".join(r["name"] for r in rows)


def tags_for_plan(db, plan_id: int) -> str:
    rows = db.execute(
        "SELECT t.name FROM tags t JOIN plan_tags pt ON pt.tag_id = t.id"
        " WHERE pt.plan_id = ? ORDER BY t.name",
        (plan_id,),
    ).fetchall()
    return ", ".join(r["name"] for r in rows)


def folder_tree(db):
    rows = db.execute(
        "SELECT f.*, (SELECT COUNT(*) FROM courses c WHERE c.folder_id = f.id) AS course_count"
        " FROM folders f ORDER BY f.name COLLATE NOCASE"
    ).fetchall()
    nodes = {r["id"]: {"row": r, "children": [], "course_count": r["course_count"]} for r in rows}
    roots = []
    for r in rows:
        node = nodes[r["id"]]
        if r["parent_id"] and r["parent_id"] in nodes:
            nodes[r["parent_id"]]["children"].append(node)
        else:
            roots.append(node)

    def sort_nodes(nodelist):
        nodelist.sort(key=lambda n: n["row"]["name"].lower())
        for n in nodelist:
            n["course_count"] = _subtree_courses(db, n)
            sort_nodes(n["children"])

    def _subtree_courses(db, node):
        ids = [node["row"]["id"]]

        def collect(n):
            for c in n["children"]:
                ids.append(c["row"]["id"])
                collect(c)

        collect(node)
        placeholders = ",".join("?" for _ in ids)
        return db.execute(
            f"SELECT COUNT(*) AS c FROM courses WHERE folder_id IN ({placeholders})", ids
        ).fetchone()["c"]

    sort_nodes(roots)
    return roots


def breadcrumb(db, folder_id: int | None):
    parts = []
    seen = set()
    while folder_id and folder_id not in seen:
        seen.add(folder_id)
        row = db.execute("SELECT id, name, parent_id FROM folders WHERE id = ?", (folder_id,)).fetchone()
        if row is None:
            break
        parts.append(row)
        folder_id = row["parent_id"]
    return list(reversed(parts))


def current_user():
    return g.get("user")


def le_exact(minutes: float, le_minutes: float) -> float | None:
    # Exakte Lerneinheiten: Minuten / Dauer einer Standard-LE
    if le_minutes and le_minutes > 0 and minutes and minutes > 0:
        return minutes / le_minutes
    return None


def le_rounded(minutes: float, le_minutes: float, tolerance_pct: float) -> int | None:
    # Ganze LE nur innerhalb des Toleranzbands (Standard +-15 %):
    # Abweichung zur naechsten ganzen LE zu gross -> None (nur exakt anzeigen)
    exact = le_exact(minutes, le_minutes)
    if exact is None:
        return None
    nearest = round(exact)
    deviation = abs(minutes - nearest * le_minutes) / le_minutes * 100
    return nearest if deviation <= (tolerance_pct or 0) else None


def le_deviation_pct(minutes: float, le_minutes: float) -> float | None:
    # Prozentuale Abweichung der Gesamtminuten von der naechsten ganzen LE
    exact = le_exact(minutes, le_minutes)
    if exact is None:
        return None
    nearest = round(exact)
    return abs(minutes - nearest * le_minutes) / le_minutes * 100


def format_le(value: float | None) -> str:
    if value is None:
        return "\u2014"
    return f"{value:.2f}".replace(".", ",")


def material_short_summary(db, exercise_id: int) -> str:
    # Kurzfassung der Materialanforderung einer Uebung,
    # z. B. "Brett: 1 je TN, 2 je Bahn; Flossen: 2 je Bahn"
    mats = db.execute(
        "SELECT COALESCE(m.name, em.name) AS name, em.per_participant, em.per_lane"
        " FROM exercise_materials em LEFT JOIN materials m ON m.id = em.material_id"
        " WHERE em.exercise_id = ?",
        (exercise_id,),
    ).fetchall()
    parts = []
    for m in mats:
        bits = []
        if m["per_participant"]:
            bits.append(f"{m['per_participant']:g} je TN")
        if m["per_lane"]:
            bits.append(f"{m['per_lane']:g} je Bahn")
        if bits:
            parts.append(f"{m['name']}: {', '.join(bits)}")
    return "; ".join(parts)


def media_with_materials(db, media: str, exercise_id: int) -> str:
    # Medien-Feld + Materialkurzfassung kombinieren
    # (Webansicht Plan/Katalog, PDF- und XLSX-Exporte nutzen dasselbe Format)
    media = (media or "").strip()
    summary = material_short_summary(db, exercise_id)
    if not summary:
        return media
    return f"{media}; {summary}" if media else summary
