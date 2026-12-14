import re

from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..auth import role_required
from ..db import get_db
from ..iprules import RULE_ACTIONS, client_ip, parse_network
from ..oidc import OIDC_SETTING_KEYS
from ..themes import (
    THEMES,
    DEFAULT_THEME,
    slugify_key,
    unique_key,
)

bp = Blueprint("admin", __name__, url_prefix="/admin")

ROLES = ("admin", "kursadmin", "trainer", "viewer")

COLOR_RE = re.compile(r"^#[0-9a-f]{6}$")

COLOR_LABELS = {
    "primary": "Primärfarbe",
    "primary_dark": "Primärfarbe dunkel",
    "bg": "Hintergrund",
    "text": "Textfarbe",
    "muted": "Sekundärer Text",
    "card": "Kartenfläche",
    "border": "Rahmenfarbe",
}


@bp.route("/")
@role_required("admin")
def dashboard():
    db = get_db()
    stats = {
        "users": db.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"],
        "courses": db.execute("SELECT COUNT(*) AS c FROM courses").fetchone()["c"],
        "plans": db.execute(
            "SELECT COUNT(*) AS c FROM training_plans"
        ).fetchone()["c"],
        "exercises": db.execute(
            "SELECT COUNT(*) AS c FROM exercises"
        ).fetchone()["c"],
        "tags": db.execute("SELECT COUNT(*) AS c FROM tags").fetchone()["c"],
        "custom_schemes": db.execute(
            "SELECT COUNT(*) AS c FROM custom_schemes"
        ).fetchone()["c"],
        "active_sessions": db.execute(
            "SELECT COUNT(*) AS c FROM sessions"
        ).fetchone()["c"],
    }
    oidc = bool(
        db.execute(
            "SELECT 1 FROM settings WHERE key = 'oidc_discovery'"
        ).fetchone()
    )
    return render_template("admin.html", stats=stats, oidc_configured=oidc)


@bp.route("/oidc", methods=["GET", "POST"])
@role_required("admin")
def oidc_settings():
    from ..oidc import get_config

    db = get_db()
    saved = False
    if request.method == "POST":
        role = request.form.get("default_role", "viewer")
        if role not in ROLES:
            role = "viewer"
        values = {
            "oidc_issuer": request.form.get("issuer", "").strip().rstrip("/"),
            "oidc_client_id": request.form.get("client_id", "").strip(),
            "oidc_redirect_uri": request.form.get("redirect_uri", "").strip(),
            "oidc_scope": request.form.get("scope", "").strip(),
            "oidc_default_role": role,
            "oidc_autocreate": "1" if request.form.get("autocreate") else "0",
        }
        secret = request.form.get("client_secret", "")
        if secret.strip():
            values["oidc_client_secret"] = secret.strip()
        old_issuer = get_config()["issuer"]
        # Leere Felder loeschen statt "" zu speichern -> Env-Fallback greift;
        # nur nicht-leeres Secret wird uebernommen (Feld leer = behalten)
        if values["oidc_issuer"] and values["oidc_issuer"] != old_issuer:
            db.execute("DELETE FROM settings WHERE key = 'oidc_discovery'")
        for key, value in values.items():
            if value:
                db.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?)"
                    " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, value),
                )
            else:
                db.execute("DELETE FROM settings WHERE key = ?", (key,))
        db.commit()
        saved = True
    cfg = get_config()
    env = {
        "issuer": cfg["issuer"] if not cfg["panel"]["oidc_issuer"] else "",
        "client_id": cfg["client_id"] if not cfg["panel"]["oidc_client_id"] else "",
        "client_secret": "gesetzt (Umgebung)" if (
            cfg["client_secret"] and not cfg["panel"]["oidc_client_secret"]
        ) else "",
        "redirect_uri": cfg["redirect_uri"] if not cfg["panel"]["oidc_redirect_uri"] else "",
        "scope": cfg["scope"] if not cfg["panel"]["oidc_scope"] else "",
    }
    return render_template(
        "admin_oidc.html",
        cfg=cfg,
        env=env,
        env_keys={
            "issuer": "OIDC_ISSUER",
            "client_id": "OIDC_CLIENT_ID",
            "client_secret": "OIDC_CLIENT_SECRET",
            "redirect_uri": "OIDC_REDIRECT_URI",
            "scope": "OIDC_SCOPE",
        },
        roles=ROLES,
        saved=saved,
        enabled=cfg["enabled"],
        setting_keys=OIDC_SETTING_KEYS,
    )


@bp.route("/darstellung", methods=["GET", "POST"])
@role_required("admin")
def appearance():
    from ..themes import available_schemes

    db = get_db()
    saved = False
    if request.method == "POST":
        scheme = request.form.get("scheme", "")
        if scheme in available_schemes(db):
            db.execute(
                "INSERT INTO settings (key, value) VALUES ('default_scheme', ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (scheme,),
            )
            db.commit()
        saved = True
    default_key = _default_key(db)
    return render_template(
        "appearance.html",
        themes=available_schemes(db),
        selected=default_key,
        default_scheme=default_key,
        is_admin_page=True,
        saved=saved,
        manage_url=url_for("admin.themes"),
    )


@bp.route("/darstellung/eigen")
@role_required("admin")
def themes():
    db = get_db()
    custom = db.execute(
        "SELECT * FROM custom_schemes ORDER BY name COLLATE NOCASE"
    ).fetchall()
    return render_template(
        "admin_themes.html",
        custom=custom,
        default_key=_default_key(db),
        builtin=THEMES,
    )


@bp.route("/darstellung/eigen/neu", methods=["GET", "POST"])
@role_required("admin")
def theme_new():
    db = get_db()
    error = None
    form = _empty_form()
    preset = request.args.get("preset", "")
    if request.method == "GET" and preset in THEMES:
        form.update({
            "primary": THEMES[preset]["primary"],
            "primary_dark": THEMES[preset]["primary_dark"],
            "bg": THEMES[preset]["bg"],
        })
    if request.method == "POST":
        form = _form_from_request()
        error = _validate(form)
        if error is None:
            key = unique_key(db, slugify_key(form["name"]))
            _save(db, key, form, insert=True)
            return redirect(url_for("admin.themes"))
    return render_template(
        "theme_form.html",
        form=form,
        error=error,
        edit_key=None,
        presets=THEMES,
    )


@bp.route("/darstellung/eigen/<key>/bearbeiten", methods=["GET", "POST"])
@role_required("admin")
def theme_edit(key):
    db = get_db()
    row = db.execute(
        "SELECT * FROM custom_schemes WHERE key = ?", (key,)
    ).fetchone()
    if row is None:
        return "Eigenes Farbschema nicht gefunden.", 404
    error = None
    form = None
    if request.method == "POST":
        form = _form_from_request()
        error = _validate(form)
        if error is None:
            _save(db, key, form, insert=False)
            return redirect(url_for("admin.themes"))
    else:
        form = {
            "name": row["name"],
            "primary": row["color_primary"],
            "primary_dark": row["color_primary_dark"],
            "bg": row["color_bg"],
            "dark": bool(row["is_dark"]),
            "text": row["color_text"],
            "muted": row["color_muted"],
            "card": row["color_card"],
            "border": row["color_border"],
        }
    return render_template(
        "theme_form.html",
        form=form,
        error=error,
        edit_key=key,
        presets=THEMES,
    )


@bp.route("/darstellung/eigen/<key>/loeschen", methods=["POST"])
@role_required("admin")
def theme_delete(key):
    db = get_db()
    row = db.execute(
        "SELECT 1 FROM custom_schemes WHERE key = ?", (key,)
    ).fetchone()
    if row is None:
        return "Eigenes Farbschema nicht gefunden.", 404
    db.execute("DELETE FROM custom_schemes WHERE key = ?", (key,))
    db.execute(
        "UPDATE users SET color_scheme = '' WHERE color_scheme = ?", (key,)
    )
    default_row = db.execute(
        "SELECT value FROM settings WHERE key = 'default_scheme'"
    ).fetchone()
    if default_row is not None and default_row["value"] == key:
        db.execute("DELETE FROM settings WHERE key = 'default_scheme'")
    db.commit()
    return redirect(url_for("admin.themes"))


def _default_key(db):
    row = db.execute(
        "SELECT value FROM settings WHERE key = 'default_scheme'"
    ).fetchone()
    if row is None:
        return DEFAULT_THEME
    from ..themes import available_schemes

    if row["value"] not in available_schemes(db):
        return DEFAULT_THEME
    return row["value"]


def _save(db, key, form, insert: bool):
    if insert:
        db.execute(
            "INSERT INTO custom_schemes (key, name, color_primary,"
            " color_primary_dark, color_bg, color_text, color_muted,"
            " color_card, color_border, is_dark)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                key,
                form["name"],
                form["primary"],
                form["primary_dark"],
                form["bg"],
                form["text"],
                form["muted"],
                form["card"],
                form["border"],
                1 if form["dark"] else 0,
            ),
        )
    else:
        db.execute(
            "UPDATE custom_schemes SET name = ?, color_primary = ?,"
            " color_primary_dark = ?, color_bg = ?, color_text = ?,"
            " color_muted = ?, color_card = ?, color_border = ?, is_dark = ?"
            " WHERE key = ?",
            (
                form["name"],
                form["primary"],
                form["primary_dark"],
                form["bg"],
                form["text"],
                form["muted"],
                form["card"],
                form["border"],
                1 if form["dark"] else 0,
                key,
            ),
        )
    db.commit()


def _empty_form():
    return {
        "name": "",
        "primary": "#2c5f8a",
        "primary_dark": "#214a6b",
        "bg": "#f4f6f9",
        "dark": False,
        "text": "",
        "muted": "",
        "card": "",
        "border": "",
    }


def _form_from_request():
    return {
        "name": request.form.get("name", "").strip(),
        "primary": request.form.get("primary", "").strip().lower(),
        "primary_dark": request.form.get("primary_dark", "").strip().lower(),
        "bg": request.form.get("bg", "").strip().lower(),
        "dark": request.form.get("dark") == "on",
        "text": request.form.get("text", "").strip().lower(),
        "muted": request.form.get("muted", "").strip().lower(),
        "card": request.form.get("card", "").strip().lower(),
        "border": request.form.get("border", "").strip().lower(),
    }


def _validate(form) -> str | None:
    if not form["name"]:
        return "Bitte einen Namen angeben."
    for field in ("primary", "primary_dark", "bg"):
        if not COLOR_RE.match(form[field]):
            return f"Ungültige Farbe im Feld {COLOR_LABELS[field]}."
    for field in ("text", "muted", "card", "border"):
        if form[field] and not COLOR_RE.match(form[field]):
            return f"Ungültige Farbe im Feld {COLOR_LABELS[field]}."
    return None


@bp.route("/ip-zugriff", defaults={"user_id": None})
@bp.route("/ip-zugriff/<int:user_id>")
@role_required("admin")
def ip_rules(user_id):
    db = get_db()
    scope_user = None
    if user_id is not None:
        scope_user = db.execute(
            "SELECT id, username FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if scope_user is None:
            return redirect(url_for("admin.ip_rules"))
    rules = db.execute(
        "SELECT * FROM ip_rules WHERE user_id IS ? ORDER BY position, id",
        (user_id,),
    ).fetchall()
    accounts = db.execute(
        "SELECT u.id, u.username, COUNT(r.id) AS rule_count FROM users u"
        " LEFT JOIN ip_rules r ON r.user_id = u.id"
        " GROUP BY u.id ORDER BY u.username COLLATE NOCASE"
    ).fetchall()
    return render_template(
        "admin_ip.html",
        rules=rules,
        scope_user=scope_user,
        accounts=accounts,
        client_ip=client_ip(),
        remote_ip=request.remote_addr,
        xff_header=(request.headers.get("X-Forwarded-For") or "").strip(),
    )


@bp.route("/ip-zugriff/regeln", methods=["POST"])
@role_required("admin")
def ip_rule_add():
    # Neue Regel: Standard (user_id leer) oder fuer ein bestimmtes Konto
    db = get_db()
    cidr = request.form.get("cidr", "").strip()
    action = request.form.get("action", "deny")
    user_raw = request.form.get("user_id", "").strip()
    user_id = int(user_raw) if user_raw.isdigit() else None
    if user_id is not None:
        exists = db.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone()
        if not exists:
            user_id = None
    if parse_network(cidr) is None:
        flash("Ungültige IP oder CIDR – Beispiel: 192.168.1.0/24")
    else:
        if action not in RULE_ACTIONS:
            action = "deny"
        pos = db.execute(
            "SELECT COALESCE(MAX(position), 0) + 1 AS p FROM ip_rules WHERE user_id IS ?",
            (user_id,),
        ).fetchone()["p"]
        db.execute(
            "INSERT INTO ip_rules (user_id, cidr, action, position) VALUES (?, ?, ?, ?)",
            (user_id, cidr, action, pos),
        )
        db.commit()
        flash("Regel hinzugefügt.")
    if user_id is not None:
        return redirect(url_for("admin.ip_rules", user_id=user_id))
    return redirect(url_for("admin.ip_rules"))


@bp.route("/ip-zugriff/regeln/<int:rule_id>/loeschen", methods=["POST"])
@role_required("admin")
def ip_rule_delete(rule_id: int):
    db = get_db()
    rule = db.execute("SELECT user_id FROM ip_rules WHERE id = ?", (rule_id,)).fetchone()
    db.execute("DELETE FROM ip_rules WHERE id = ?", (rule_id,))
    db.commit()
    if rule and rule["user_id"] is not None:
        return redirect(url_for("admin.ip_rules", user_id=rule["user_id"]))
    return redirect(url_for("admin.ip_rules"))


@bp.route("/ip-zugriff/regeln/<int:rule_id>/bewegen", methods=["POST"])
@role_required("admin")
def ip_rule_move(rule_id: int):
    # Reihenfolge innerhalb des eigenen Geltungsbereichs aendern (Standard oder
    # Konto): Regel mit Nachbar tauschen, Positionen neu vergeben
    db = get_db()
    direction = request.form.get("direction")
    rule = db.execute("SELECT user_id FROM ip_rules WHERE id = ?", (rule_id,)).fetchone()
    if rule is not None:
        ids = [
            r["id"]
            for r in db.execute(
                "SELECT id FROM ip_rules WHERE user_id IS ? ORDER BY position, id",
                (rule["user_id"],),
            )
        ]
        if rule_id in ids:
            i = ids.index(rule_id)
            j = i - 1 if direction == "up" else i + 1
            if 0 <= j < len(ids):
                ids[i], ids[j] = ids[j], ids[i]
                for pos, rid in enumerate(ids, start=1):
                    db.execute("UPDATE ip_rules SET position = ? WHERE id = ?", (pos, rid))
                db.commit()
        if rule["user_id"] is not None:
            return redirect(url_for("admin.ip_rules", user_id=rule["user_id"]))
    return redirect(url_for("admin.ip_rules"))


@bp.route("/ip-zugriff/<int:user_id>/zuruecksetzen", methods=["POST"])
@role_required("admin")
def ip_rule_reset(user_id: int):
    # Eigene Konto-Regeln loeschen -> wieder Standard-Regeln fuer dieses Konto
    db = get_db()
    db.execute("DELETE FROM ip_rules WHERE user_id = ?", (user_id,))
    db.commit()
    flash("Konto-Regeln gelöscht – es gelten wieder die Standard-Regeln.")
    return redirect(url_for("admin.ip_rules", user_id=user_id))
