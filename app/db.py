import os
import sqlite3

from flask import g

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_db_path(), timeout=15)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA journal_mode = WAL")
        g.db.execute("PRAGMA busy_timeout = 15000")
    return g.db


def current_db_path():
    from flask import current_app

    return current_app.config["DATABASE"]


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app):
    os.makedirs(os.path.dirname(app.config["DATABASE"]), exist_ok=True)
    with open(SCHEMA_PATH, "r", encoding="utf-8") as fh:
        script = fh.read()
    conn = sqlite3.connect(app.config["DATABASE"], timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(script)
        _ensure_column(conn, "users", "color_scheme", "TEXT NOT NULL DEFAULT ''")
        # IP-Zugriffsregeln pro Account zuschaltbar (Default: aus = keine Einschraenkung)
        _ensure_column(conn, "users", "ip_rules_enabled", "INTEGER NOT NULL DEFAULT 0")
        _migrate_users_role(conn)
        _migrate_course_shares(conn)
        _ensure_column(conn, "courses", "owner_id", "INTEGER REFERENCES users(id)")
        for col, ddl in (
            ("course_year", "TEXT NOT NULL DEFAULT ''"),
            ("course_time", "TEXT NOT NULL DEFAULT ''"),
            ("le_minutes", "INTEGER NOT NULL DEFAULT 45"),
            ("lane_length", "REAL"),
            ("lanes", "INTEGER"),
            ("participants", "INTEGER"),
            ("trainers", "INTEGER"),
            ("le_preference", "TEXT NOT NULL DEFAULT 'both'"),
            ("le_tolerance", "REAL NOT NULL DEFAULT 15"),
        ):
            _ensure_column(conn, "courses", col, ddl)
        _backfill_course_owner(conn)
        # Verbrauchsmaterial wird im Materialbedarf summiert, Geraete nur max. gleichzeitig
        _ensure_column(conn, "materials", "is_consumable", "INTEGER NOT NULL DEFAULT 0")
        # Theorie/Praxis-Unterscheidung: Einheiten ohne Bahnen/Strecke,
        # Katalogeintraege nur im passenden Bereich anbieten
        _ensure_column(conn, "training_plans", "unit_type", "TEXT NOT NULL DEFAULT 'praxis'")
        _ensure_column(conn, "exercises", "scope", "TEXT NOT NULL DEFAULT 'praxis'")
        _ensure_column(conn, "materials", "scope", "TEXT NOT NULL DEFAULT 'praxis'")
        _ensure_column(conn, "exercises", "laps", "INTEGER")
        _ensure_column(conn, "exercises", "distance_m", "REAL")
        _ensure_column(conn, "plan_items", "laps", "INTEGER")
        _ensure_column(conn, "plan_items", "distance_m", "REAL")
        _ensure_column(conn, "exercise_materials", "material_id", "INTEGER REFERENCES materials(id) ON DELETE SET NULL")
        _backfill_material_catalog(conn)
        _migrate_units_to_plans(conn)
        conn.commit()
    finally:
        conn.close()


def _ensure_column(conn, table: str, column: str, definition: str):
    # Sanfte Migration: Spalte nur hinzufuegen, wenn sie noch fehlt
    # (bestehende Datenbanken bleiben so ohne Import/Export aktualisiert)
    cols = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _migrate_users_role(conn):
    # users-Tabelle mit altem CHECK (ohne kursadmin) wird neu aufgebaut,
    # da SQLite CHECK-Constraints nicht per ALTER TABLE aenderbar sind
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'"
    ).fetchone()
    if row is None or "kursadmin" in (row["sql"] or ""):
        return
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute(
        "CREATE TABLE users_new ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " username TEXT NOT NULL UNIQUE,"
        " name TEXT NOT NULL DEFAULT '',"
        " email TEXT NOT NULL DEFAULT '',"
        " password_hash TEXT,"
        " role TEXT NOT NULL DEFAULT 'viewer' CHECK (role IN"
        " ('admin', 'kursadmin', 'trainer', 'viewer')),"
        " auth_source TEXT NOT NULL DEFAULT 'local' CHECK (auth_source IN ('local', 'oidc')),"
        " oidc_sub TEXT UNIQUE,"
        " color_scheme TEXT NOT NULL DEFAULT '',"
        " active INTEGER NOT NULL DEFAULT 1,"
        " created_at TEXT NOT NULL DEFAULT (datetime('now')),"
        " updated_at TEXT NOT NULL DEFAULT (datetime('now')))"
    )
    conn.execute(
        "INSERT INTO users_new SELECT id, username, name, email, password_hash,"
        " role, auth_source, oidc_sub, color_scheme, active, created_at, updated_at"
        " FROM users"
    )
    conn.execute("DROP TABLE users")
    conn.execute("ALTER TABLE users_new RENAME TO users")
    conn.commit()
    conn.execute("PRAGMA foreign_keys = ON")


def _migrate_course_shares(conn):
    # course_shares mit altem CHECK (ohne Stufe 'export') neu aufbauen,
    # da SQLite CHECK-Constraints nicht per ALTER TABLE aenderbar sind
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'course_shares'"
    ).fetchone()
    if row is None or "export" in (row["sql"] or ""):
        return
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute(
        "CREATE TABLE course_shares_new ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,"
        " user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,"
        " permission TEXT NOT NULL DEFAULT 'view' CHECK (permission IN"
        " ('view', 'export', 'edit')),"
        " created_at TEXT NOT NULL DEFAULT (datetime('now')))"
    )
    # Alte 'view'-Freigaben behalten ihre Bedeutung: weiter Ansehen
    conn.execute(
        "INSERT INTO course_shares_new SELECT id, course_id, user_id, permission, created_at"
        " FROM course_shares"
    )
    conn.execute("DROP TABLE course_shares")
    conn.execute("ALTER TABLE course_shares_new RENAME TO course_shares")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_course_shares_course ON course_shares(course_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_course_shares_user ON course_shares(user_id)"
    )
    conn.commit()
    conn.execute("PRAGMA foreign_keys = ON")


def _backfill_course_owner(conn):
    # Bestehende Kurse ohne Besitzer: zuerst Ersteller, sonst erster Admin
    conn.execute(
        "UPDATE courses SET owner_id = created_by"
        " WHERE owner_id IS NULL AND created_by IS NOT NULL"
        " AND EXISTS (SELECT 1 FROM users WHERE id = courses.created_by)"
    )
    conn.execute(
        "UPDATE courses SET owner_id = (SELECT MIN(id) FROM users WHERE role = 'admin')"
        " WHERE owner_id IS NULL"
        " AND EXISTS (SELECT 1 FROM users WHERE role = 'admin')"
    )


def _backfill_material_catalog(conn):
    # Materialkatalog aus bisherigen Freitext-Namen der Übungs-Materialien
    # einmalig befüllen; exercise_materials.material_id verknüpfen
    names = [
        row[0]
        for row in conn.execute(
            "SELECT DISTINCT name FROM exercise_materials"
            " WHERE name != '' AND material_id IS NULL"
        ).fetchall()
    ]
    for name in names:
        conn.execute("INSERT OR IGNORE INTO materials (name) VALUES (?)", (name,))
    conn.execute(
        "UPDATE exercise_materials SET material_id = ("
        " SELECT id FROM materials WHERE materials.name = exercise_materials.name)"
        " WHERE material_id IS NULL AND name != ''"
    )


def _migrate_units_to_plans(conn):
    # Alte course_units (Gesamtplan-Eintraege) werden einmalig in
    # Trainingsplaene mit je einer Planzeile umgewandelt
    rows = conn.execute(
        "SELECT u.* FROM course_units u"
        " WHERE NOT EXISTS (SELECT 1 FROM training_plans p WHERE p.course_id = u.course_id)"
        " ORDER BY u.course_id, u.position, u.id"
    ).fetchall()
    for u in rows:
        cur = conn.execute(
            "INSERT INTO training_plans (title, theme, course_id, position)"
            " VALUES (?, ?, ?, ?)",
            (u["topic"], u["topic"], u["course_id"], u["position"]),
        )
        conn.execute(
            "INSERT INTO plan_items (plan_id, position, duration_minutes, content)"
            " VALUES (?, 0, ?, ?)",
            (cur.lastrowid, u["duration_minutes"], u["notes"]),
        )
