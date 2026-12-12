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
        _migrate_units_to_plans(conn)
        conn.commit()
    finally:
        conn.close()


def _ensure_column(conn, table: str, column: str, definition: str):
    cols = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _migrate_units_to_plans(conn):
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
